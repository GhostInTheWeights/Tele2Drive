"""A small WebDAV server so that Windows can show the drive in File Explorer.

It listens on this PC only. Deleting and overwriting are refused.
"""
import shutil
import time
import threading
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape

BLOCK = 1024 * 1024
JUNK = {"desktop.ini", "thumbs.db", "autorun.inf"}
METHODS = "OPTIONS, PROPFIND, PROPPATCH, GET, HEAD, PUT, MKCOL, MOVE, LOCK, UNLOCK"


class Server(ThreadingHTTPServer):
    def __init__(self, drive, cache, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.drive = drive
        self.cache = Path(cache)
        shutil.rmtree(self.cache, ignore_errors=True)
        self.cache.mkdir(parents=True)
        self.cache_lock = threading.Lock()
        # Explorer creates an empty file before sending the contents. Telegram
        # rejects empty files, so these are only remembered until data arrives.
        self.empty = set()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", headers=()):
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def xml(self, status, inner, headers=()):
        body = f'<?xml version="1.0" encoding="utf-8"?>{inner}'.encode()
        self.reply(status, body, [("Content-Type", "application/xml; charset=utf-8"), *headers])

    def name(self, url=None):
        path = unquote(urlsplit(url or self.path).path)
        parts = [p for p in path.split("/") if p not in ("", ".")]
        if ".." in parts or "\\" in path:
            raise ValueError("bad path")
        return "/".join(parts)

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except ConnectionError:
            self.close_connection = True

    def parse_request(self):
        if not super().parse_request():
            return False
        # Keep web pages in a browser from using the drive.
        host = self.headers.get("Host", "").rsplit(":", 1)[0].lower()
        if host not in ("127.0.0.1", "localhost") or "Origin" in self.headers:
            self.close_connection = True
            self.reply(403)
            return False
        return True

    def body(self, out=None):
        """Reads the request body, which must happen before replying."""
        left = int(self.headers.get("Content-Length") or 0)
        total = left
        while left:
            block = self.rfile.read(min(BLOCK, left))
            if not block:
                raise ConnectionError("upload cut off")
            if out:
                out.write(block)
            left -= len(block)
        return total

    def run(self, action):
        try:
            action()
        except ConnectionError:
            raise
        except FileNotFoundError:
            self.reply(409)
        except (FileExistsError, ValueError) as error:
            print(f"refused: {error}")
            self.reply(403)
        except OSError as error:
            print(f"error: {error}")
            self.reply(502)

    def kind(self, name):
        drive = self.server.drive
        if not name or name in drive.folders():
            return "folder"
        if drive.info(name) or name in self.server.empty:
            return "file"
        return None

    def entry(self, name, kind):
        size, _, added = self.server.drive.info(name) or (0, None, None) if kind == "file" else (0, None, None)
        stamp = added or 0
        href = "/" + quote(name) + ("/" if kind == "folder" and name else "")
        props = (f"<D:displayname>{escape(name.rsplit('/', 1)[-1])}</D:displayname>"
                 f"<D:getlastmodified>{formatdate(stamp, usegmt=True)}</D:getlastmodified>"
                 f"<D:creationdate>{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(stamp))}</D:creationdate>")
        if kind == "folder":
            props += "<D:resourcetype><D:collection/></D:resourcetype>"
        else:
            props += f"<D:resourcetype/><D:getcontentlength>{size}</D:getcontentlength>"
        return (f"<D:response><D:href>{href}</D:href><D:propstat><D:prop>{props}</D:prop>"
                "<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")

    def do_OPTIONS(self):
        self.body()
        self.reply(200, headers=[("DAV", "1, 2"), ("Allow", METHODS), ("MS-Author-Via", "DAV")])

    def do_PROPFIND(self):
        def action():
            self.body()
            name = self.name()
            kind = self.kind(name)
            if not kind:
                return self.reply(404)
            entries = [self.entry(name, kind)]
            if kind == "folder" and self.headers.get("Depth") != "0":
                drive = self.server.drive
                children = {p: "file" for p in self.server.empty}
                children.update({p: "file" for p, _ in drive.list()})
                children.update({p: "folder" for p in drive.folders()})
                entries += [self.entry(p, k) for p, k in sorted(children.items())
                            if p.rpartition("/")[0] == name]
            self.xml(207, f'<D:multistatus xmlns:D="DAV:">{"".join(entries)}</D:multistatus>')

        self.run(action)

    def do_PROPPATCH(self):
        # Windows sets file times and attributes; accept and ignore them.
        self.body()
        self.xml(207, '<D:multistatus xmlns:D="DAV:"><D:response>'
                      f'<D:href>{quote(unquote(urlsplit(self.path).path))}</D:href>'
                      '<D:propstat><D:prop/><D:status>HTTP/1.1 200 OK</D:status></D:propstat>'
                      '</D:response></D:multistatus>')

    def do_GET(self):
        def action():
            self.body()
            name = self.name()
            if name in self.server.empty:
                return self.reply(200)
            row = self.server.drive.info(name)
            if not row:
                return self.reply(404)
            size, digest, _ = row
            if self.command == "HEAD":
                self.send_response(200)
                self.send_header("Content-Length", str(size))
                return self.end_headers()
            cached = self.server.cache / digest
            with self.server.cache_lock:
                if not cached.exists():
                    print(f"downloading {name}")
                    self.server.drive.get(name, cached)
            self.send_response(200)
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Type", "application/octet-stream")
            self.end_headers()
            with open(cached, "rb") as source:
                shutil.copyfileobj(source, self.wfile, BLOCK)

        self.run(action)

    do_HEAD = do_GET

    def do_PUT(self):
        def action():
            if "Content-Length" not in self.headers:
                self.close_connection = True
                return self.reply(411)
            with TemporaryDirectory() as tmp:
                source = Path(tmp) / "upload"
                with open(source, "wb") as out:
                    size = self.body(out)
                name = self.name()
                leaf = name.rsplit("/", 1)[-1]
                if leaf.lower() in JUNK or leaf.startswith("~$"):
                    return self.reply(403)
                drive = self.server.drive
                if self.kind(name) and name not in self.server.empty:
                    raise FileExistsError(f"will not overwrite: {name}")
                drive._check_parent(name)
                if not size:
                    self.server.empty.add(name)
                else:
                    print(f"uploading {name} ({size} bytes)")
                    drive.put(source, name)
                    self.server.empty.discard(name)
                    print(f"uploaded {name}")
                self.reply(201)

        self.run(action)

    def do_MKCOL(self):
        def action():
            self.body()
            self.server.drive.mkdir(self.name())
            self.reply(201)

        self.run(action)

    def do_MOVE(self):
        def action():
            self.body()
            old, new = self.name(), self.name(self.headers.get("Destination", ""))
            if self.kind(new):
                return self.reply(412)  # never replace anything
            if old in self.server.empty:
                self.server.empty.remove(old)
                self.server.empty.add(new)
            else:
                self.server.drive.rename(old, new)
            self.reply(201)

        self.run(action)

    def do_DELETE(self):
        self.body()
        self.reply(403)

    def do_LOCK(self):
        # Explorer insists on locks. With one user they can be a formality.
        def action():
            self.body()
            if not self.kind(self.name()):
                self.server.drive._check_parent(self.name())
                self.server.empty.add(self.name())
            token = f"opaquelocktoken:{time.time_ns()}"
            self.xml(200, '<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
                          '<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope>'
                          '<D:depth>0</D:depth><D:timeout>Second-3600</D:timeout>'
                          f'<D:locktoken><D:href>{token}</D:href></D:locktoken>'
                          '</D:activelock></D:lockdiscovery></D:prop>', [("Lock-Token", f"<{token}>")])

        self.run(action)

    def do_UNLOCK(self):
        self.body()
        self.reply(204)


def serve(drive, cache, port):
    server = Server(drive, cache, port)
    print(f"Drive server running. In another window:  net use T: http://127.0.0.1:{port}/")
    print("Keep this window open. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        shutil.rmtree(server.cache, ignore_errors=True)
