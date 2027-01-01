import tempfile
import unittest
from collections import deque
from pathlib import Path

from tdlib_backend import TdlibBackend


def state(name):
    return {"@type": "updateAuthorizationState",
            "authorization_state": {"@type": "authorizationState" + name}}


class FakeTdlib:
    """Answers the way TDLib's documented JSON interface does."""

    def __init__(self, cache):
        self.cache = cache
        self.events = deque([state("WaitTdlibParameters")])
        self.stored = {}
        self.fail_upload = False

    def receive(self):
        return self.events.popleft() if self.events else None

    def send(self, q):
        kind, extra = q["@type"], q.get("@extra")

        def reply(**fields):
            self.events.append({"@type": "ok", **fields, "@extra": extra})

        if kind == "setTdlibParameters":
            reply()
            self.events.append(state("WaitPhoneNumber"))
        elif kind == "setAuthenticationPhoneNumber":
            reply()
            self.events.append(state("WaitCode"))
        elif kind == "checkAuthenticationCode":
            if q["code"] != "11111":
                reply(**{"@type": "error", "message": "PHONE_CODE_INVALID"})
            else:
                reply()
                self.events.append(state("Ready"))
        elif kind == "getMe":
            reply(id=7)
        elif kind == "createPrivateChat":
            reply(id=7)
        elif kind == "sendMessage":
            assert q["chat_id"] == 7
            path = Path(q["input_message_content"]["document"]["document"]["path"])
            reply(id=1)
            if self.fail_upload:
                self.events.append({"@type": "updateMessageSendFailed",
                                    "old_message_id": 1, "error": {"message": "nope"}})
            else:
                self.stored[100] = path.read_bytes()
                self.events.append({"@type": "updateMessageSendSucceeded",
                                    "old_message_id": 1, "message": {"id": 100}})
        elif kind == "getMessage":
            reply(content={"document": {"document": {"id": q["message_id"]}}})
        elif kind == "downloadFile":
            self.cache.write_bytes(self.stored[q["file_id"]])
            reply(local={"path": str(self.cache)})
        elif kind == "deleteFile":
            reply()


class TdlibBackendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.fake = FakeTdlib(self.root / "cache")
        codes = iter(["00000", "11111"])  # one wrong code, then the right one
        self.backend = TdlibBackend(self.fake, self.root, "1", "hash",
                                    ask=lambda _: "+10000000000",
                                    ask_secret=lambda _: next(codes))

    def tearDown(self):
        self.tmp.cleanup()

    def test_upload_returns_final_id_and_downloads(self):
        source, out = self.root / "in", self.root / "out"
        source.write_bytes(b"hello")
        self.assertEqual(self.backend.upload(source), 100)
        self.backend.download(100, out)
        self.assertEqual(out.read_bytes(), b"hello")

    def test_failed_upload_raises(self):
        source = self.root / "in"
        source.write_bytes(b"hello")
        self.fake.fail_upload = True
        with self.assertRaises(OSError):
            self.backend.upload(source)


if __name__ == "__main__":
    unittest.main()
