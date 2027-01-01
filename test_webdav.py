import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from tgdrive import Drive, FolderBackend
from webdav import Server


class WebDavTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.drive = Drive(root / "index.db", FolderBackend(root / "messages"), part_size=10)
        self.server = Server(self.drive, root / "cache", 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.http = HTTPConnection("127.0.0.1", self.server.server_port)

    def tearDown(self):
        self.http.close()
        self.server.shutdown()
        self.server.server_close()
        self.drive.close()
        self.tmp.cleanup()

    def ask(self, method, path, body=None, **headers):
        self.http.request(method, path, body, headers)
        response = self.http.getresponse()
        return response.status, response.read()

    def test_explorer_style_upload_then_read(self):
        data = b"x" * 25
        self.assertEqual(self.ask("PUT", "/a%20b.txt", b"")[0], 201)
        self.assertEqual(self.ask("LOCK", "/a%20b.txt")[0], 200)
        self.assertEqual(self.ask("PUT", "/a%20b.txt", data)[0], 201)
        self.assertEqual(self.ask("GET", "/a%20b.txt"), (200, data))
        status, listing = self.ask("PROPFIND", "/", Depth="1")
        self.assertEqual(status, 207)
        self.assertIn(b"a%20b.txt", listing)

    def test_folders_and_rename(self):
        self.assertEqual(self.ask("MKCOL", "/New%20folder")[0], 201)
        self.assertEqual(self.ask("MOVE", "/New%20folder", Destination="/pics")[0], 201)
        self.assertEqual(self.ask("PUT", "/pics/1.bin", b"one")[0], 201)
        self.assertEqual(self.ask("MOVE", "/pics", Destination="/photos")[0], 201)
        self.assertEqual(self.ask("GET", "/photos/1.bin"), (200, b"one"))
        self.assertEqual(self.ask("GET", "/pics/1.bin")[0], 404)

    def test_no_delete_or_overwrite(self):
        self.ask("PUT", "/keep.txt", b"first")
        self.ask("PUT", "/other.txt", b"other")
        self.assertEqual(self.ask("DELETE", "/keep.txt")[0], 403)
        self.assertEqual(self.ask("PUT", "/keep.txt", b"second")[0], 403)
        self.assertEqual(self.ask("PUT", "/keep.txt", b"")[0], 403)
        self.assertEqual(self.ask("MOVE", "/other.txt", Destination="/keep.txt")[0], 412)
        self.assertEqual(self.ask("GET", "/keep.txt"), (200, b"first"))

    def test_web_pages_are_refused(self):
        status, _ = self.ask("PUT", "/x", b"x", Origin="https://example.com")
        self.assertEqual(status, 403)
        self.assertEqual(self.drive.list(), [])


if __name__ == "__main__":
    unittest.main()
