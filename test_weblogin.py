import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from tdlib_backend import TdlibBackend
from test_tdlib_backend import FakeTdlib
from weblogin import LoginPage


class WebLoginTest(unittest.TestCase):
    def test_full_login_through_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = LoginPage(open_browser=lambda url: None)
            result = []

            def login():
                result.append(TdlibBackend(
                    FakeTdlib(Path(tmp) / "cache"), tmp, "1", "hash",
                    ask=page.text, ask_secret=page.secret, report=page.error))
                page.finish()

            thread = threading.Thread(target=login, daemon=True)
            thread.start()
            while not hasattr(page, "url"):
                thread.join(0.01)

            def post(value):
                data = urlencode({"value": value}).encode()
                return urlopen(Request(page.url, data), timeout=30).read().decode()

            self.assertIn("Phone number", urlopen(page.url, timeout=30).read().decode())
            with self.assertRaises(HTTPError):  # no token, no access
                urlopen(page.url.split("?")[0], timeout=30)
            self.assertIn("Login code", post("+10000000000"))
            self.assertIn("PHONE_CODE_INVALID", post("00000"))
            self.assertIn("Logged in", post("11111"))
            thread.join(30)
            self.assertEqual(result[0].chat_id, 7)


if __name__ == "__main__":
    unittest.main()
