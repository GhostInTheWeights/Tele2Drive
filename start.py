"""Logs in (in the browser, first time only), then connects the drive."""
import argparse
import json
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import requirements
from tgdrive import Drive, FolderBackend
from webdav import Server
from weblogin import LoginPage

HERE = Path(__file__).resolve().parent
DLL = HERE / "tdlib" / "tdjson.dll"


def telegram(data):
    from tdlib_backend import TdJson, TdlibBackend

    transport = TdJson(DLL)
    page = LoginPage()
    saved = data / "credentials.json"
    keys = json.loads(saved.read_text(encoding="utf-8-sig")) if saved.is_file() else {}
    while not (str(keys.get("api_id", "")).isdigit() and keys.get("api_hash")):
        keys = page.ask([("api_id", "api_id (from my.telegram.org)", False),
                         ("api_hash", "api_hash", True)])
        page.error("api_id must be a number")
        saved.write_text(json.dumps(keys), encoding="utf-8")
    page.error("")

    def report(error):
        if "API_ID_INVALID" in str(error):
            saved.unlink(missing_ok=True)
            raise SystemExit("Telegram rejected the api_id or api_hash. Run Telegram Drive.bat again.")
        page.error(error)

    backend = TdlibBackend(transport, data, keys["api_id"], keys["api_hash"],
                           ask=page.text, ask_secret=page.secret, report=report)
    page.finish()
    return backend


def connect(letter, port):
    shown = subprocess.run(["net", "use", letter], capture_output=True, text=True).stdout
    if f"127.0.0.1@{port}" not in shown:
        if os.path.exists(letter + "\\"):
            print(f"{letter} is already in use. Try: Telegram Drive.bat --drive U:")
            return False
        url = f"http://127.0.0.1:{port}/"
        if subprocess.run(["net", "use", letter, url, "/persistent:no"]).returncode:
            return False
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    f"(New-Object -ComObject Shell.Application).NameSpace('{letter}\\')"
                    ".Self.Name='Telegram'"])
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--drive", default="T:")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--test", metavar="FOLDER", help="use a local folder, not Telegram")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    letter = args.drive[0].upper() + ":"

    # Windows would let a second server share the port, so look first.
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", args.port)) == 0:
            raise SystemExit(f"Port {args.port} is busy. Is the drive already running?")

    problems = requirements.missing(DLL.parent)
    if requirements.offer_vc_install(problems):
        problems = requirements.missing(DLL.parent)
    if problems:
        raise SystemExit("Please install or fix these, then run again:\n\n- " + "\n- ".join(problems))

    data = Path(args.test) if args.test else HERE / "data" / "telegram"
    data.mkdir(parents=True, exist_ok=True)
    backend = FolderBackend(data / "messages") if args.test else telegram(data.resolve())
    drive = Drive(data / "index.db", backend)
    server = Server(drive, data / "webcache", args.port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    connected = False
    try:
        connected = connect(letter, args.port)
        if connected:
            print(f"{letter} is ready. Keep this window open. Press Ctrl+C to stop.")
            if not args.no_open:
                os.startfile(letter + "\\")
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        if connected:
            subprocess.run(["net", "use", letter, "/delete", "/y"])
        server.shutdown()
        server.server_close()
        drive.close()
        if not args.test:
            backend.close()


if __name__ == "__main__":
    main()
