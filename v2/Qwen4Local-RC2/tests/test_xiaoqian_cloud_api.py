"""Temporary credentials and simulated HTTPS only."""
import json
from pathlib import Path
import tempfile
import threading
from time import monotonic
import unittest
from unittest.mock import patch

from xiaoqian_cloud_api import (CloudAPI, MAX_RESPONSE, Transport, endpoint, init_cloud,
                                load_cloud, read_cloud, save_provider_key)


class CloudAPITests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg = dict(provider="Demo", endpoint="https://example.invalid/v1/chat/completions",
                        keywords=[], model="example", enabled=True)
        self.connect = self.enterContext(patch("xiaoqian_cloud_api.http.client.HTTPSConnection"))
        self.session = self.connect.return_value
        self.response = self.session.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.read.return_value = json.dumps(dict(choices=[dict(
            message=dict(role="assistant",content="是的"), finish_reason="stop")])).encode()
        self.transport = Transport(self.cfg, "fake-provider")
        self.cloud = CloudAPI(self.cfg, "test", self.transport)

    def test_dpapi_key_bound_to_config_and_no_network_at_start(self):
        self.assertIsNone(load_cloud(self.folder))
        init_cloud(self.folder)
        self.assertIsNone(load_cloud(self.folder))
        path = self.folder / "xiaoqian-cloud.json"
        path.write_text(json.dumps(self.cfg), encoding="utf-8-sig")
        init_cloud(self.folder)
        cfg = read_cloud(self.folder)
        save_provider_key(self.folder, cfg, "fake-provider")
        self.assertTrue(all(b"fake-provider" not in f.read_bytes() for f in self.folder.iterdir()))
        self.assertIsInstance(load_cloud(self.folder), CloudAPI)
        for field, value in (("model","replacement"), ("endpoint","https://other.invalid/v1/chat/completions")):
            path.write_text(json.dumps({**self.cfg,field:value}),encoding="utf8")
            with self.assertRaises(Exception):
                load_cloud(self.folder)
        self.connect.assert_not_called()

    def test_https_only_no_embedded_secret(self):
        self.assertEqual(endpoint("https://EXAMPLE.invalid:443/v1/chat/completions/"), self.cfg["endpoint"])
        for invalid in ("http://example.invalid/v1/chat/completions","https://x@y.invalid/v1/chat/completions",
                        "https://x.invalid/v1/chat/completions?key=xx","https://x.invalid/a#b",
                        "https://x.invalid/../chat/completions","https://x.invalid/v1"):
            with self.assertRaises(ValueError):
                endpoint(invalid)

    def send(self):
        preview = self.cloud.request("prepare", {"question":"選定的問題"})
        return self.cloud.request("send", {"request_id":preview["request_id"],"confirmed":True})

    def test_transport_only_approved_text_not_history(self):
        result = self.send()
        self.assertEqual(result["reply"], "是的")
        self.assertNotIn("fake-provider", str(result))
        self.session.request.assert_called_once()
        method, path, body, headers = self.session.request.call_args.args
        self.assertEqual((method,path), ("POST","/v1/chat/completions"))
        self.assertEqual(json.loads(body), {"model":"example","messages":[{"role":"user","content":"選定的問題"}],
                                            "max_tokens":1024, "stream":False})
        self.assertEqual(headers["Authorization"],"Bearer fake-provider")
        self.response.read.assert_called_once_with(MAX_RESPONSE+1)

    def test_no_redirect_retry_or_tool_call(self):
        for status, body in ((302,b"secret"),(500,b"secret"),(200,b"x"*(MAX_RESPONSE+1)),
                             (200,b"invalid"), (200,b'{"choices":[{"finish_reason":"tool_calls"}]}')):
            self.session.request.reset_mock()
            self.response.status = status
            self.response.read.return_value = body
            self.assertEqual(self.send(), {"status":"unavailable"})
            self.session.request.assert_called_once()

    def test_cancel_during_response_discards_late_reply_and_interrupts_socket(self):
        reading, release = threading.Event(), threading.Event()
        sock = self.session.sock
        def blocked_read(limit):
            self.session.sock = None
            reading.set()
            release.wait(2)
            return b"{}"
        self.response.read.side_effect = blocked_read
        sock.shutdown.side_effect = lambda how: release.set()
        rid = self.cloud.request("prepare", {"question":"測試取消"})["request_id"]
        replies = []
        def send():
            replies.append(self.cloud.request("send", {"request_id":rid, "confirmed":True}))
        t = threading.Thread(target=send)
        t.start()
        try:
            self.assertTrue(reading.wait(1))
            self.assertEqual(self.cloud.request("cancel", {"request_id":rid})["status"], "cancelled")
            t.join(1)
            self.assertEqual(replies, [{"status":"cancelled"}])
            sock.shutdown.assert_called_once()
        finally:
            release.set()
            t.join(2)
            self.assertTrue(self.transport._flight.acquire(timeout=1))
            self.transport._flight.release()

    def test_cancel_or_deadline_during_connect_never_sends(self):
        for cancel_early in (False, True):
            self.session.request.reset_mock()
            release = threading.Event()
            started = threading.Event()
            def delayed():
                started.set()
                release.wait(2)
            self.session.connect.side_effect = delayed
            cancel = threading.Event()
            preview = self.cloud.handoff.prepare("不可送出")
            timer = threading.Timer(.04, cancel.set)
            if cancel_early:
                timer.start()
            try:
                with self.assertRaises(TimeoutError):
                    self.transport(preview, cancel=cancel, deadline=monotonic()+(.8 if cancel_early else .12))
                self.assertTrue(started.is_set())
            finally:
                release.set()
                timer.cancel()
            self.assertTrue(self.transport._flight.acquire(timeout=1))
            self.transport._flight.release()
            self.session.request.assert_not_called()
