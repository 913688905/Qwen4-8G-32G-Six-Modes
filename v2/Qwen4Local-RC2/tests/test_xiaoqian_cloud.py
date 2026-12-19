"""No UI, network, or model. Uses only standard-library fakes."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock, patch

from xiaoqian_cloud import CloudHandoff, Preview, Reply, Result


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.adapter = Mock(return_value=Reply("private answer", ("untrusted citation",), 27))
        self.cloud = CloudHandoff(self.adapter, provider="Example", model="test-model")

    def test_disabled(self):
        off = CloudHandoff()
        self.assertIsNone(off.prepare("question"))
        self.assertEqual(off.send(self.cloud.prepare("question"), confirmed=True), Result("disabled"))
        for provider in ("", "\n", "\u202emodel", None, "x" * 81):
            with self.assertRaises(ValueError):
                CloudHandoff(self.adapter, provider=provider, model="x")

    def test_exact_text_only_and_no_replay(self):
        p = self.cloud.prepare("private question\n第二行", summary="approved summary")
        with self.assertRaises(AttributeError):
            p.summary = "changed"
        self.adapter.assert_not_called()
        result = self.cloud.send(p, confirmed=True)
        self.assertEqual(result, Result("ok", self.adapter.return_value))
        self.adapter.assert_called_once()
        sent, = self.adapter.call_args.args
        self.assertIs(sent, p)
        self.assertEqual(tuple(sent), (p.request_id, "Example", "test-model",
                                      "private question\n第二行", "approved summary", 1024))
        self.assertEqual(set(self.adapter.call_args.kwargs), {"deadline", "cancel"})
        self.assertNotIn("private", repr(p))
        self.assertNotIn("approved", str(p))
        self.assertNotIn("private answer", repr(result))
        self.assertEqual(self.cloud.send(p, confirmed=True), Result("stale"))
        self.adapter.assert_called_once()

    def test_only_explicit_confirmation(self):
        for value in (False, None, 1, "yes", [True]):
            p = self.cloud.prepare("question")
            self.assertEqual(self.cloud.send(p, confirmed=value), Result("declined"))
            self.assertEqual(self.cloud.send(p, confirmed=True), Result("stale"))
        self.assertEqual(self.cloud.send(self.cloud.prepare("question")), Result("declined"))
        self.adapter.assert_not_called()

    def test_copy_changed_foreign_superseded_and_cancelled(self):
        old = self.cloud.prepare("first")
        current = self.cloud.prepare("second")
        foreign = CloudHandoff(self.adapter, provider="Example", model="test-model")
        self.assertEqual(foreign.send(current, confirmed=True), Result("stale"))
        for stale in (None, old, Preview(*current), current._replace(summary="exfiltrate")):
            self.assertFalse(self.cloud.cancel(stale))
            self.assertEqual(self.cloud.send(stale, confirmed=True), Result("stale"))
        self.assertTrue(self.cloud.cancel(current))
        self.assertEqual(self.cloud.send(current, confirmed=True), Result("stale"))
        self.adapter.assert_not_called()

    def test_invalid_edit_also_invalidates_old_approval(self):
        for bad in ("", "   ", "ab\x00", "x\x85", "x\ud800", "\u202eabcd", b"file", "q" * 4097):
            p = self.cloud.prepare("first")
            with self.assertRaises(ValueError):
                self.cloud.prepare(bad)
            self.assertEqual(self.cloud.send(p, confirmed=True), Result("stale"))
        for bad in (None, "s" * 2049, {"file": "screenshot"}, "a\r\nb"):
            with self.assertRaises(ValueError):
                self.cloud.prepare("ok", summary=bad)
        self.adapter.assert_not_called()

    @patch("xiaoqian_cloud.monotonic", side_effect=[0, 60, 61, 62, 92])
    def test_expiration_and_late_reply(self, clock):
        self.assertEqual(self.cloud.send(self.cloud.prepare("old"), confirmed=True), Result("expired"))
        self.adapter.assert_not_called()
        self.assertEqual(self.cloud.send(self.cloud.prepare("new"), confirmed=True), Result("timeout"))
        self.adapter.assert_called_once()
        self.assertEqual(self.adapter.call_args.kwargs["deadline"], 92)

    def test_bad_replies_are_never_exposed(self):
        for bad in (None, {}, Reply(""), Reply("x" * 16385), Reply("x\x1b"),
                    Reply("x", ["url"]), Reply("x", ("bad\nlink",)), Reply("x", ("x",) * 9),
                    Reply("x", total_tokens=True), Reply("x", total_tokens=-1)):
            self.adapter.return_value = bad
            self.assertEqual(self.cloud.send(self.cloud.prepare("q"), confirmed=True), Result("invalid_reply"))

    def test_failure_has_no_details_or_retries(self):
        for error, state in ((TimeoutError, "timeout"), (OSError, "unavailable")):
            self.adapter.reset_mock()
            self.adapter.side_effect = error("secret detail")
            self.assertEqual(self.cloud.send(self.cloud.prepare("q"), confirmed=True), Result(state))
            self.adapter.assert_called_once()
        self.adapter.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.cloud.send(self.cloud.prepare("q"), confirmed=True)
        self.assertIsNotNone(self.cloud.prepare("new"))

    def test_cancel_in_flight_and_single_dispatch(self):
        started = Event()
        def wait_for_cancel(request, *, deadline, cancel):
            started.set()
            cancel.wait(3)
            return Reply("ignore this late answer")

        self.adapter.side_effect = wait_for_cancel
        p = self.cloud.prepare("question")
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.cloud.send, p, confirmed=True)
            self.assertTrue(started.wait(2))
            self.assertIsNone(self.cloud.prepare("another"))
            self.assertEqual(self.cloud.send(p, confirmed=True), Result("busy"))
            self.assertTrue(self.cloud.cancel(p))
            self.assertEqual(future.result(timeout=2), Result("cancelled"))
        self.adapter.assert_called_once()
        self.assertFalse(self.cloud.cancel(p))
        self.assertIsNotNone(self.cloud.prepare("next"))
