import os
import tempfile
import unittest
from pathlib import Path

from tgdrive import Drive, FolderBackend


class DriveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.backend = FolderBackend(self.root / "messages")
        self.drive = Drive(self.root / "index.db", self.backend, part_size=10)

    def tearDown(self):
        self.drive.close()
        self.tmp.cleanup()

    def make(self, data):
        path = self.root / "source"
        path.write_bytes(data)
        return path

    def test_round_trip_at_part_boundaries(self):
        for size in (0, 1, 10, 11, 35):
            data = os.urandom(size)
            self.drive.put(self.make(data), f"docs\\{size}.bin")
            out = self.root / f"out{size}"
            self.drive.get(f"docs/{size}.bin", out)
            self.assertEqual(out.read_bytes(), data)

    def test_refuses_to_overwrite_and_bad_paths(self):
        source = self.make(b"hello")
        self.drive.put(source, "a.txt")
        with self.assertRaises(FileExistsError):
            self.drive.put(source, "a.txt")
        with self.assertRaises(FileExistsError):
            self.drive.get("a.txt", source)
        with self.assertRaises(ValueError):
            self.drive.put(source, "../x")

    def test_failed_upload_is_not_listed(self):
        def fail(path):
            raise OSError("network down")

        self.backend.upload = fail
        with self.assertRaises(OSError):
            self.drive.put(self.make(b"x" * 25), "b.bin")
        self.assertEqual(self.drive.list(), [])

    def test_damaged_part_saves_nothing(self):
        self.drive.put(self.make(b"x" * 25), "c.bin")
        (self.root / "messages" / "2").write_bytes(b"damaged")
        out = self.root / "out"
        with self.assertRaises(OSError):
            self.drive.get("c.bin", out)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
