"""A one-time login page, served to this PC only.

It starts only if Telegram asks for something. Nothing typed into it is logged.
"""
import html
import queue
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Tele2Drive login</title>{refresh}
<style>body{{font:16px system-ui;max-width:24rem;margin:3rem auto;padding:0 1rem}}
input,button{{font:inherit;width:100%;box-sizing:border-box;padding:.6rem;margin:.3rem 0 1rem}}
.error{{color:#b00020}}</style><h1>Tele2Drive</h1>{body}"""


class LoginPage:
    def __init__(self, open_browser=webbrowser.open):
        self.open_browser = open_browser
        self.token = secrets.token_urlsafe(16)
        self.server = None
        self.changed = threading.Condition()
        self.answers = queue.Queue()
        self.fields = None  # [(name, label, is_secret)] while waiting for input
        self.message = ""
        self.done = False
        self.seen_done = threading.Event()

    def ask(self, fields):
        """Shows a form and waits until it is submitted."""
        if not self.server:
            self._start()
        with self.changed:
            self.fields = fields
            self.changed.notify_all()
        return self.answers.get()

    def text(self, label):
        return self.ask([("value", label, False)])["value"]

    def secret(self, label):
        return self.ask([("value", label, True)])["value"]

    def error(self, message):
        self.message = str(message)

    def finish(self):
        if not self.server:
            return
        with self.changed:
            self.done = True
            self.changed.notify_all()
        self.seen_done.wait(10)
        self.server.shutdown()
        self.server.server_close()

    def _start(self):
        page = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def allowed(self):
                url = urlsplit(self.path)
                host = f"127.0.0.1:{self.server.server_port}"
                token = parse_qs(url.query).get("t", [""])[0]
                return (self.headers.get("Host") == host
                        and self.headers.get("Origin") in (None, f"http://{host}")
                        and secrets.compare_digest(token.encode(), page.token.encode()))

            def send(self, status, text="", headers=()):
                body = text.encode()
                self.send_response(status)
                for key, value in [("Content-Type", "text/html; charset=utf-8"),
                                   ("Cache-Control", "no-store"),
                                   ("Content-Length", str(len(body))), *headers]:
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if not self.allowed():
                    return self.send(403)
                with page.changed:
                    page.changed.wait_for(lambda: page.fields or page.done, timeout=20)
                    self.send(200, page.render())
                    if page.done:
                        page.seen_done.set()

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                form = parse_qs(self.rfile.read(min(length, 10000)).decode())
                if not self.allowed():
                    return self.send(403)
                with page.changed:
                    if page.fields:
                        answer = {name: form.get(name, [""])[0].strip()
                                  for name, _, _ in page.fields}
                        page.fields, page.message = None, ""
                        page.answers.put(answer)
                self.send(303, headers=[("Location", self.path)])

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/?t={self.token}"
        print(f"Log in using the page that opens in your browser:\n{self.url}")
        self.open_browser(self.url)

    def render(self):
        refresh = ""
        if self.done:
            body = "<p>Logged in. Your drive is opening. You can close this tab.</p>"
        elif self.fields:
            inputs = "".join(
                f'<label>{html.escape(label)}<input name="{name}" required autofocus '
                f'autocomplete="off" type="{"password" if hidden else "text"}"></label>'
                for name, label, hidden in self.fields)
            body = (f'<p class="error">{html.escape(self.message)}</p>'
                    f'<form method="post">{inputs}<button>Continue</button></form>')
        else:
            refresh = '<meta http-equiv="refresh" content="1">'
            body = "<p>Waiting for Telegram...</p>"
        return PAGE.format(refresh=refresh, body=body)
