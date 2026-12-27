"""No executable or real security threat is launched by these tests."""

import ctypes
import io
import json
import os
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from tracelens import installer as e
from tracelens.investigation import Investigation, exercise
from tracelens.protection import Interview, Protection
from tracelens.ui import W

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
CONTENT = b"Ordinary test bytes"
DIGEST = sha256(CONTENT).hexdigest()
INFO = dict.fromkeys(e.REQUIRED, True) | dict(
    AMRunningMode="Normal",
    DefenderSignaturesOutOfDate=False,
    Signature="Valid",
    Publisher="Example",
)
PASS = e.report("REVIEW", "human review", info=INFO, digest=DIGEST, size=len(CONTENT), amsi=1)


@contextmanager
def fake_stream(path):
    yield io.BytesIO(CONTENT)


class FakeAmsi:
    def __init__(self, status=0, result=32768):
        self.status = status
        self.result = result
        self.closed = False

    def AmsiInitialize(self, name, ptr):
        ptr._obj.value = 20
        return 0

    def AmsiScanBuffer(self, context, buffer, length, name, session, out):
        self.contents = ctypes.string_at(buffer, length)
        if self.result is not None:
            out._obj.value = self.result
        return self.status

    def AmsiUninitialize(self, ctx):
        self.closed = True


class Policy(TestCase):
    def test_sized_read_covers_whole_file_and_rejects_size_changes(self):
        from tempfile import TemporaryFile
        from types import SimpleNamespace

        with TemporaryFile() as stream:
            stream.write(CONTENT)
            stream.seek(0)
            self.assertEqual(e.read_installer(stream), CONTENT)
            for size in (0, len(CONTENT) - 1, len(CONTENT) + 1, e.MAX_SIZE + 1):
                stream.seek(0)
                with patch.object(e.os, "fstat", return_value=SimpleNamespace(st_size=size)):
                    with self.assertRaises(e.Refused):
                        e.read_installer(stream)


    def test_amsi_detected_admin_denied_and_uncertain(self):
        for code in (32768, 40000, 16384, 20479):
            self.assertEqual(e.decide(DIGEST, INFO, code)[0], "BLOCKED")
        for code in (-1, None, False, 5, 20480, 0xFFFFFFFF):
            self.assertEqual(e.decide(DIGEST, INFO, code)[0], "HELD")
        for code in (0, 1):
            self.assertEqual(e.decide(DIGEST, INFO, code)[0], "REVIEW")

    def test_incomplete_windows_checks_refuse(self):
        for key in INFO:
            reduced = INFO.copy()
            del reduced[key]
            self.assertEqual(e.decide(DIGEST, reduced, 1)[0], "HELD")
        for item in (
            {"Signature": "NotSigned"},
            {"AMRunningMode": "Passive"},
            {"DefenderSignaturesOutOfDate": True},
        ):
            self.assertEqual(e.decide(DIGEST, INFO | item, 0)[0], "HELD")

    def test_harmless_marker_and_modified_marker(self):
        self.assertEqual(e.demo()["state"], "BLOCKED")
        self.assertFalse(e.may_review(e.demo()))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ordinary.txt"
            path.write_bytes(CONTENT)
            with patch.object(e, "DEMO_FILE", path):
                self.assertEqual(e.demo()["state"], "HELD")

    def test_amsi_initialization_cleanup_and_embedded_nul(self):
        fake = FakeAmsi()
        self.assertEqual(e.amsi_scan(b"abc\0xyz", "text", fake), 32768)
        self.assertEqual(fake.contents, b"abc\0xyz")
        self.assertTrue(fake.closed)

    def test_amsi_requires_both_success_and_a_written_result(self):
        for code in (0, 1):
            fake = FakeAmsi(result=code)
            self.assertEqual(e.amsi_scan(CONTENT, "file", fake), code)
            self.assertTrue(fake.closed)
        for status, result in ((-1, 0), (0, None)):
            with self.subTest(status=status, result=result):
                fake = FakeAmsi(status, result)
                with self.assertRaisesRegex(e.Refused, "usable scan result"):
                    e.amsi_scan(CONTENT, "file", fake)
                self.assertTrue(fake.closed)

    def test_timeout(self):
        with patch.object(e.subprocess, "run", side_effect=TimeoutExpired("scan", 48)):
            self.assertEqual(e.scan_process("sample.exe")["state"], "HELD")

    def test_no_launch_after_detection_change_or_mismatch(self):
        path = Path("mock.exe")
        with (
            patch.object(e, "pinned", fake_stream),
            patch.object(e.os, "startfile", create=True) as open_mock,
        ):
            for bad in (
                PASS | {"amsi": 32768},
                PASS | {"state": "HELD"},
                PASS | {"demo": True},
                PASS | {"digest": "0" * 64},
                PASS | {"info": INFO | {"Publisher": "Changed"}},
            ):
                with self.assertRaises(e.Refused):
                    e.verified_open(path, PASS, bad)
            wrong = PASS | {"digest": "f" * 64}
            with self.assertRaises(e.Refused):
                e.verified_open(path, wrong, wrong)
            open_mock.assert_not_called()

    def test_positive_path_stops_at_mocked_shell(self):
        with (
            patch.object(e, "pinned", fake_stream),
            patch.object(e, "system_folder", return_value=Path("mock")),
            patch.object(e.os, "startfile", create=True) as opened,
        ):
            e.verified_open(Path("example.exe"), PASS, PASS)
            opened.assert_called_once()

    @skipUnless(os.name == "nt", "Requires a live Windows antimalware interface")
    def test_windows_inert_scan_without_launch(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "inert.exe"
            p.write_bytes(CONTENT)
            with e.pinned(p) as stream:
                self.assertEqual(stream.read(), CONTENT)
            # Exercise the real worker once. An unsigned file must stay closed
            # even on a Windows host whose AMSI provider returns no verdict.
            item = e.scan_process(p)
            self.assertEqual(item["state"], "HELD", item["reason"])
            self.assertFalse(e.may_review(item))
            if "amsi" in item:
                self.assertIs(type(item["amsi"]), int)
                self.assertEqual(item["digest"], DIGEST)
            else:
                # A timeout, broken worker or unrelated refusal must still fail.
                self.assertEqual(item["reason"], "Windows did not return a usable scan result.")
                print("Live AMSI returned no verdict. Verified that the worker held the file.")


class Screens(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def test_screen_demo_has_no_live_scan_or_launch(self):
        with patch.object(e, "scan_process") as scan, patch.object(e, "verified_open") as launch:
            win = Interview()
            self.addCleanup(win.close)
            self.assertEqual(win.panel.item["state"], "BLOCKED")
            win.panel.confirm()
            win.panel.start(Path("ignored.exe"), "Manual")
            self.assertFalse(win.panel.open.isEnabled())
            scan.assert_not_called()
            launch.assert_not_called()

    def test_ml_feedback_omits_names(self):
        case = exercise()
        self.assertLess(case.score, 0)
        dlg = Investigation(case)
        dlg.choice.setCurrentText("Expected")
        self.assertEqual(case.feedback, "Expected")
        self.assertNotIn("Backup", json.dumps(case.evidence()))
        dlg.close()

    def test_autoscan_limits_and_never_opens(self):
        panel = Protection()
        self.addCleanup(panel.close)
        root = Path("local")
        panel.enqueue(root, ["test.exe"])
        self.assertFalse(panel.pending)
        panel.auto.setChecked(True)
        panel.enqueue(root, ["test.exe", "demo.msi", "file.py", "nested/app.exe"])
        self.assertEqual(len(panel.pending), 2)
        panel.show_result(root / "test.exe", PASS, "Folder")
        self.assertFalse(panel.open.isEnabled())
        with patch.object(e, "verified_open") as opened:
            panel.confirm()
            opened.assert_not_called()
        panel.auto.setChecked(False)
        self.assertFalse(panel.pending)
        panel.stop()

    def test_block_result_from_background_worker(self):
        panel = Protection()
        self.addCleanup(panel.close)
        with patch.object(e, "scan_process", return_value=e.report("BLOCKED", "test", amsi=32768)):
            panel.start(Path("fixture.exe"), "Manual")
            end = time.monotonic() + 3
            while panel.busy and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.003)
            self.assertFalse(panel.busy)
            self.assertEqual(panel.badge.text(), "BLOCKED")
            self.assertFalse(panel.open.isEnabled())
        panel.stop()
