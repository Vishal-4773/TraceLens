"""Exercise Windows metadata comparisons even on non-Windows runners."""

import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tracelens import guard


class FileMetadataTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "weights.bin"
        self.path.write_bytes(b"sample")
        self.digest = hashlib.sha256(b"sample").hexdigest()
        stat = self.path.lstat()
        self.path_info = {
            name: getattr(stat, name)
            for name in ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        }
        self.path_info["st_birthtime_ns"] = self.path_info["st_ctime_ns"]
        self.handle_info = self.path_info.copy()
        self.handle_info["st_ctime_ns"] += 50000

    def scan(self, *, opened=None, after=None, final=None):
        head = self.handle_info if opened is None else opened
        end = head if after is None else after
        last = self.path_info if final is None else final
        with (
            patch.object(guard, "_WINDOWS", True),
            patch.object(
                Path,
                "lstat",
                side_effect=[SimpleNamespace(**self.path_info), SimpleNamespace(**last)],
            ),
            patch.object(
                os, "fstat", side_effect=[SimpleNamespace(**head), SimpleNamespace(**end)]
            ),
        ):
            return guard.check(self.path, self.digest)["status"]

    def test_path_creation_time_can_differ_from_handle_change_time(self):
        self.assertEqual(self.scan(), "Match")
        self.path.write_bytes(b"tamper")
        self.assertEqual(self.scan(), "Changed")

    def test_replaced_or_modified_file_is_refused(self):
        for key in ("st_dev", "st_ino", "st_mtime_ns", "st_size", "st_birthtime_ns"):
            with self.subTest(key=key):
                changed = self.handle_info | {key: self.handle_info[key] + 1}
                self.assertEqual(self.scan(opened=changed), "Unavailable")

    def test_detect_change_during_read_using_each_clock(self):
        self.assertEqual(self.scan(after=self.handle_info | {"st_ctime_ns": 37}), "Unavailable")
        self.assertEqual(self.scan(final=self.path_info | {"st_ctime_ns": 37}), "Unavailable")
        self.assertEqual(
            self.scan(final=self.path_info | {"st_ino": 37 + self.path_info["st_ino"]}),
            "Unavailable",
        )

    def test_fingerprint_after_rewrite(self):
        self.path.write_bytes(b"new")
        self.assertEqual(guard.check(self.path, self.digest)["status"], "Changed")
