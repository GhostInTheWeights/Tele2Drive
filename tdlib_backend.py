"""Saved Messages as a storage backend, through Telegram's TDLib (tdjson.dll).

Login details are typed at the prompts on this PC. TDLib keeps the logged-in
session under the data folder: anyone who copies it can use the account.
"""
import ctypes
import getpass
import itertools
import json
import shutil
import time
from pathlib import Path


class TdJson:
    """The three C functions of tdjson that we need."""

    def __init__(self, dll):
        lib = ctypes.CDLL(str(dll))
        lib.td_create_client_id.restype = ctypes.c_int
        lib.td_send.argtypes = [ctypes.c_int, ctypes.c_char_p]
        lib.td_receive.argtypes = [ctypes.c_double]
        lib.td_receive.restype = ctypes.c_char_p
        lib.td_execute.argtypes = [ctypes.c_char_p]
        lib.td_execute.restype = ctypes.c_char_p
        # TDLib logs verbosely by default; keep only errors.
        lib.td_execute(b'{"@type":"setLogVerbosityLevel","new_verbosity_level":1}')
        self.lib = lib
        self.client = lib.td_create_client_id()

    def send(self, query):
        self.lib.td_send(self.client, json.dumps(query).encode())

    def receive(self):
        raw = self.lib.td_receive(1.0)
        return json.loads(raw) if raw else None


class TdlibBackend:
    def __init__(self, transport, folder, api_id, api_hash,
                 ask=input, ask_secret=getpass.getpass, report=print):
        self.report = report
        self.transport = transport
        self.folder = Path(folder)
        self.numbers = itertools.count(1)
        self.sent = {}  # temporary message id -> final send update
        self.state = None
        self._login(int(api_id), api_hash, ask, ask_secret)
        # Saved Messages is the private chat with yourself.
        me = self.call({"@type": "getMe"})
        self.chat_id = self.call(
            {"@type": "createPrivateChat", "user_id": me["id"], "force": False}
        )["id"]

    def _next(self, deadline):
        while time.monotonic() < deadline:
            event = self.transport.receive()
            if event is None:
                continue
            kind = event["@type"]
            if kind == "updateAuthorizationState":
                self.state = event["authorization_state"]["@type"]
            elif kind in ("updateMessageSendSucceeded", "updateMessageSendFailed"):
                self.sent[event["old_message_id"]] = event
            return event
        raise OSError("Telegram did not answer in time")

    def call(self, query, timeout=3600):
        number = next(self.numbers)
        self.transport.send({**query, "@extra": number})
        deadline = time.monotonic() + timeout
        while True:
            event = self._next(deadline)
            if event.get("@extra") == number:
                if event["@type"] == "error":
                    raise OSError(f"Telegram: {event['message']}")
                return event

    def _login(self, api_id, api_hash, ask, ask_secret):
        # TDLib starts sending updates only after the first request.
        self.transport.send({"@type": "getOption", "name": "version"})
        deadline = time.monotonic() + 900
        handled = None
        while self.state != "authorizationStateReady":
            if self.state == handled:
                self._next(deadline)
                continue
            handled = self.state
            if handled == "authorizationStateWaitTdlibParameters":
                query = {
                    "@type": "setTdlibParameters",
                    "database_directory": str(self.folder / "session"),
                    "files_directory": str(self.folder / "cache"),
                    "use_message_database": True,
                    "api_id": api_id,
                    "api_hash": api_hash,
                    "system_language_code": "en",
                    "device_model": "PC drive tool",
                    "application_version": "0.1",
                }
            elif handled == "authorizationStateWaitPhoneNumber":
                query = {"@type": "setAuthenticationPhoneNumber",
                         "phone_number": ask("Phone number with country code: ")}
            elif handled == "authorizationStateWaitCode":
                query = {"@type": "checkAuthenticationCode",
                         "code": ask_secret("Login code from Telegram: ")}
            elif handled == "authorizationStateWaitPassword":
                query = {"@type": "checkAuthenticationPassword",
                         "password": ask_secret("Two-step verification password: ")}
            else:
                raise OSError(f"unsupported login step: {handled}")
            try:
                self.call(query)
            except OSError as error:
                if handled == "authorizationStateWaitTdlibParameters":
                    raise
                self.report(error)
                handled = None  # ask again

    def upload(self, path):
        message = self.call({
            "@type": "sendMessage",
            "chat_id": self.chat_id,
            "input_message_content": {
                "@type": "inputMessageDocument",
                "document": {
                    "@type": "inputDocument",
                    "document": {"@type": "inputFileLocal", "path": str(path)},
                    "disable_content_type_detection": True,  # keep the exact bytes
                },
            },
        })
        # The first answer carries a temporary id; wait for the real one.
        deadline = time.monotonic() + 6 * 3600
        while message["id"] not in self.sent:
            self._next(deadline)
        result = self.sent.pop(message["id"])
        if result["@type"] == "updateMessageSendFailed":
            raise OSError(f"upload failed: {result['error']['message']}")
        return result["message"]["id"]

    def download(self, message_id, dest):
        message = self.call({"@type": "getMessage", "chat_id": self.chat_id,
                             "message_id": message_id})
        file_id = message["content"]["document"]["document"]["id"]
        file = self.call({"@type": "downloadFile", "file_id": file_id, "priority": 1,
                          "offset": 0, "limit": 0, "synchronous": True}, timeout=6 * 3600)
        shutil.copyfile(file["local"]["path"], dest)
        self.call({"@type": "deleteFile", "file_id": file_id})  # free the cache copy

    def close(self):
        self.transport.send({"@type": "close"})
        deadline = time.monotonic() + 30
        while self.state != "authorizationStateClosed":
            self._next(deadline)
