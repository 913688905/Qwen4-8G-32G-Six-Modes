# SPDX-License-Identifier: Apache-2.0
"""Offline tests for the documentation example, including the frozen replay stdout format."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "v2" / "reproduce")]
import verify_rc2 as verify
import replay


def simulated(reserve):
    """Use the real replay formatter with deterministic stub timings. No network call."""
    steps = iter(replay.packets("lookup", 4))
    route = dict(mode="4", key="4_ext_basalt", capacity=131072, pool_workers=11,
                 vram_reserve_mib=reserve)

    def local_stub(path, data=None, **kwargs):
        if path == "/health":
            return dict(loaded=False, busy=False, dedicated_text=reserve == 320)
        if path == "/v1/plan":
            return route
        if path != "/v1/chat/completions":
            raise AssertionError(path)
        name, expected, gold = next(steps)
        if data != expected:
            raise AssertionError(name)
        tokens = {"warm": 4, "key": 7, "math": 19}.get(name, 512)
        duration = 100 if name == "warm" else (10 if reserve == 1152 else 9)
        return dict(route=dict(route, reuse=name != "warm"),
                    usage=dict(prompt_tokens=102030 if name == "key" else 50, completion_tokens=tokens),
                    timings=dict(generation_s=duration, first_token_s=1.25, visible_s=1.5),
                    choices=[dict(message=dict(content=str(gold)), finish_reason="stop")])

    capture = io.StringIO()
    with contextlib.redirect_stdout(capture), mock.patch.object(
            replay.time, "perf_counter", side_effect=range(0, 1200, 100)):
        replay.verify(replay.PACKAGE)
        replay.play(replay.PACKAGE, "lookup", 4, reserve, local_stub)
    return capture.getvalue()


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.logs = [simulated(1152), simulated(320)]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = Path(tmp.name) / "a", Path(tmp.name) / "b"
        self.a.write_text(self.logs[0], encoding="utf-16")
        self.b.write_text(self.logs[1], encoding="utf-8-sig")

    def test_powershell_output_and_exclusion_of_warmup(self):
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture):
            verify.compare(self.a, self.b)
        self.assertIn("50.000 -> 45.000 s | saved 10.00%", capture.getvalue())

    def test_slowdown_is_signed(self):
        self.assertAlmostEqual(verify.saving(10, 10.5), -5)
        self.assertEqual(f"{verify.saving(51.547, 42.172):.2f}", "18.19")

    def test_invalid_logs(self):
        for text in ("", self.logs[1][:-15], self.logs[1] * 2, self.logs[0],
                     self.logs[1].replace('"exact": true', '"exact": false, "exact": true')):
            self.b.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                verify.compare(self.a, self.b)

    def test_mismatches(self):
        for n, field, value in [
            (0, "reuse", True), (1, "output_tokens", 511), (2, "reserve_mib", 1152),
            (3, "question", "story"), (3, "input_tokens", 102029), (3, "same_prompt_length", False),
            (3, "exact", False), (4, "exact", None), (4, "output_tokens", 20), (5, "workers", 8),
            (5, "cached", 1), (1, "generation_s", -1), (1, "first_s", 99), (3, "client_s", 0),
            (1, "generation_s", float("nan")), (5, "window", 524288), (2, "key", "other"),
        ]:
            with self.subTest(field=field, item=n):
                lines = self.logs[1].splitlines()
                row = json.loads(lines[n + 1])
                if value is None:
                    row.pop(field)
                else:
                    row[field] = value
                lines[n + 1] = json.dumps(row)
                self.b.write_text("\n".join(lines), encoding="utf-8")
                with self.assertRaises((ValueError, KeyError)):
                    verify.compare(self.a, self.b)

    def test_reject_unverified_file_before_opening_archive(self):
        with self.assertRaisesRegex(ValueError, "Wrong ZIP"):
            verify.check_history(self.b)


if __name__ == "__main__":
    unittest.main()
