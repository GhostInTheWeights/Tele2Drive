"""Store files as parts in a message store, with a local SQLite index.

Without --telegram, a local folder stands in for Saved Messages.
There is deliberately no delete command.
"""
import argparse
import getpass
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

PART_SIZE = 1900 * 1024 * 1024  # under Telegram's 2 GB per-file cap
BLOCK = 1024 * 1024


class FolderBackend:
    """Stand-in for Saved Messages: each "message" is a numbered file."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def upload(self, path):
        number = max((int(p.name) for p in self.folder.iterdir()), default=0) + 1
        shutil.copyfile(path, self.folder / str(number))
        return number

    def download(self, message_id, dest):
        shutil.copyfile(self.folder / str(message_id), dest)


def normalize(name):
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise ValueError(f"invalid drive path: {name!r}")
    return "/".join(parts)


class Drive:
    def __init__(self, index_path, backend, part_size=PART_SIZE):
        self.backend = backend
        self.part_size = part_size
        self.lock = threading.RLock()  # guards the index
        self.transfer = threading.Lock()  # one Telegram transfer at a time
        self.db = sqlite3.connect(index_path, check_same_thread=False)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS files("
            " path TEXT PRIMARY KEY, size INTEGER, sha256 TEXT);"
            "CREATE TABLE IF NOT EXISTS parts("
            " path TEXT, number INTEGER, message_id INTEGER,"
            " PRIMARY KEY(path, number));"
            "CREATE TABLE IF NOT EXISTS folders(path TEXT PRIMARY KEY);"
        )
        if "added" not in [c[1] for c in self.db.execute("PRAGMA table_info(files)")]:
            self.db.execute("ALTER TABLE files ADD COLUMN added REAL")

    def close(self):
        self.db.close()

    def list(self):
        with self.lock:
            return self.db.execute("SELECT path, size FROM files ORDER BY path").fetchall()

    def info(self, name):
        """(size, sha256, added) for a file, or None."""
        with self.lock:
            return self.db.execute(
                "SELECT size, sha256, added FROM files WHERE path=?", (name,)
            ).fetchone()

    def folders(self):
        """Folders made by mkdir, plus those implied by file names."""
        with self.lock:
            found = {row[0] for row in self.db.execute("SELECT path FROM folders")}
            for path in found | {path for path, _ in self.list()}:
                while "/" in path:
                    path = path.rsplit("/", 1)[0]
                    found.add(path)
            return found

    def _check_free(self, name):
        if self.info(name) or name in self.folders():
            raise FileExistsError(f"already on the drive: {name}")

    def _check_parent(self, name):
        if "/" in name and name.rsplit("/", 1)[0] not in self.folders():
            raise FileNotFoundError(f"no such folder for: {name}")

    def mkdir(self, name):
        name = normalize(name)
        with self.lock, self.db:
            self._check_free(name)
            self._check_parent(name)
            self.db.execute("INSERT INTO folders VALUES(?)", (name,))

    def rename(self, old, new):
        """Changes the index only; the messages in Telegram are untouched."""
        old, new = normalize(old), normalize(new)
        with self.lock, self.db:
            is_folder = old in self.folders()
            if not is_folder and not self.info(old):
                raise FileNotFoundError(f"not on the drive: {old}")
            self._check_free(new)
            self._check_parent(new)
            if is_folder and new.startswith(old + "/"):
                raise ValueError("cannot move a folder into itself")
            for table in ("files", "parts", "folders"):
                self.db.execute(
                    f"UPDATE {table} SET path = ? || substr(path, ?)"
                    " WHERE path = ? OR substr(path, 1, ?) = ?",
                    (new, len(old) + 1, old, len(old) + 1, old + "/"),
                )

    def put(self, source, name):
        name = normalize(name)
        self._check_free(name)
        digest, size, message_ids = hashlib.sha256(), 0, []
        with tempfile.TemporaryDirectory() as tmp, open(source, "rb") as src:
            part = Path(tmp) / "part"
            while True:
                written = 0
                with open(part, "wb") as out:
                    while written < self.part_size:
                        block = src.read(min(BLOCK, self.part_size - written))
                        if not block:
                            break
                        out.write(block)
                        digest.update(block)
                        written += len(block)
                if not written:
                    break
                size += written
                with self.transfer:
                    message_ids.append(self.backend.upload(part))
        # Recorded only once every part has uploaded.
        with self.lock, self.db:
            self._check_free(name)
            self.db.execute("INSERT INTO files VALUES(?,?,?,?)",
                            (name, size, digest.hexdigest(), time.time()))
            self.db.executemany(
                "INSERT INTO parts VALUES(?,?,?)",
                [(name, n, m) for n, m in enumerate(message_ids)],
            )

    def get(self, name, dest):
        name = normalize(name)
        row = self.info(name)
        if not row:
            raise FileNotFoundError(f"not on the drive: {name}")
        dest = Path(dest)
        if dest.exists():
            raise FileExistsError(f"will not overwrite: {dest}")
        with self.lock:
            ids = self.db.execute(
                "SELECT message_id FROM parts WHERE path=? ORDER BY number", (name,)
            ).fetchall()
        digest = hashlib.sha256()
        # Work next to the destination so the final rename is on one disk.
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            part, whole = Path(tmp) / "part", Path(tmp) / "whole"
            with open(whole, "wb") as out:
                for (message_id,) in ids:
                    with self.transfer:
                        self.backend.download(message_id, part)
                    with open(part, "rb") as piece:
                        while block := piece.read(BLOCK):
                            out.write(block)
                            digest.update(block)
            if digest.hexdigest() != row[1]:
                raise OSError(f"checksum mismatch for {name}; nothing saved")
            os.rename(whole, dest)


def telegram_backend(folder, dll):
    from tdlib_backend import TdJson, TdlibBackend

    if not Path(dll).is_file():
        raise FileNotFoundError(f"TDLib not found: {dll}")
    transport = TdJson(Path(dll).resolve())
    saved = folder / "credentials.json"
    keys = json.loads(saved.read_text(encoding="utf-8-sig")) if saved.is_file() else {}
    api_id = str(keys.get("api_id") or "").strip() or input("api_id: ")
    api_hash = str(keys.get("api_hash") or "").strip() or getpass.getpass("api_hash (hidden): ")
    return TdlibBackend(transport, folder.resolve(), api_id, api_hash)


def main():
    parser = argparse.ArgumentParser(description="Files in Saved Messages")
    parser.add_argument("--data", default=str(Path(__file__).with_name("data")))
    parser.add_argument("--telegram", action="store_true", help="use your Saved Messages")
    parser.add_argument("--tdjson", default=str(Path(__file__).with_name("tdlib") / "tdjson.dll"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ls")
    for command, first, second in (("put", "source", "name"), ("get", "name", "dest")):
        p = sub.add_parser(command)
        p.add_argument(first)
        p.add_argument(second)
    sub.add_parser("serve", help="show the files as a network drive").add_argument(
        "--port", type=int, default=8790)
    args = parser.parse_args()

    data = Path(args.data)
    if args.telegram:
        data = data / "telegram"  # its own index, apart from test files
    data.mkdir(parents=True, exist_ok=True)
    drive = backend = None
    try:
        if args.telegram:
            backend = telegram_backend(data, args.tdjson)
        else:
            backend = FolderBackend(data / "messages")
        drive = Drive(data / "index.db", backend)
        if args.command == "ls":
            for path, size in drive.list():
                print(f"{size:>12}  {path}")
        elif args.command == "serve":
            from webdav import serve

            serve(drive, data / "webcache", args.port)
        elif args.command == "put":
            drive.put(args.source, args.name)
        else:
            drive.get(args.name, args.dest)
    except (OSError, ValueError) as error:
        parser.exit(1, f"error: {error}\n")
    finally:
        if drive:
            drive.close()
        if args.telegram and backend:
            backend.close()


if __name__ == "__main__":
    main()
