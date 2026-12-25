# SPDX-License-Identifier: Apache-2.0
"""Offline Windows tests. Run with the framework's Python 3.11 and dependencies."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "v2" / "Qwen4Local-RC2"
sys.path.insert(0, str(ROOT / "src"))
with patch.dict(os.environ, QW4_BASE=str(ROOT / "templates")):
    import basalt_release as release


class LauncherTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.launcher = Path(scratch.name).resolve() / "python.exe"
        self.launcher.write_bytes(b"test data, never executed")

    def test_only_reproduced_digests(self):
        self.assertEqual(release.PY080_LAUNCHERS, {
            "97e3805ca87a66e5727163905523d45d7bd41e8d26ccd939d3c29ee92c78789e",
            "d47cdb9156c49a956032572db1cfed8d3a68273439d8465f097289d3afef41c8",
        })

    def test_match_then_tamper(self):
        digest = hashlib.sha256(self.launcher.read_bytes()).hexdigest()
        with patch.object(release, "PY080_LAUNCHERS", frozenset({digest})):
            release.verify_py080(self.launcher)
            self.launcher.write_bytes(b"test data, never executeD")
            with self.assertRaisesRegex(release.Busy, "SHA-256"):
                release.verify_py080(self.launcher)

    def test_unknown_even_at_expected_size(self):
        for size in (46592, 262144):
            with self.subTest(size=size):
                self.launcher.write_bytes(bytes(size))
                with self.assertRaisesRegex(release.Busy, hashlib.sha256(bytes(size)).hexdigest()):
                    release.verify_py080(self.launcher)

    def test_missing_and_directory(self):
        for path in (self.launcher.with_suffix(".missing"), self.launcher.parent):
            with self.subTest(path=path), self.assertRaisesRegex(release.Busy, "unverified"):
                release.verify_py080(path)

    def test_redirect_rejected_before_read(self):
        with patch.object(Path, "resolve", return_value=self.launcher.with_suffix(".other")):
            with self.assertRaisesRegex(release.Busy, "real path"):
                release.verify_py080(self.launcher)

    def test_unreadable(self):
        with patch.object(Path, "open", side_effect=PermissionError):
            with self.assertRaisesRegex(release.Busy, "unverified"):
                release.verify_py080(self.launcher)


if __name__ == "__main__":
    unittest.main()
