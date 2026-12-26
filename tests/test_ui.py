"""Desktop checks run offscreen and use only temporary directories."""

import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tracelens.dashboard import Dashboard
from tracelens.lab import ReleaseLab
from tracelens.ui import STYLE, W


class InterfaceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(STYLE)

    def test_drill_down_and_export(self):
        win = ReleaseLab()
        try:
            win.show()
            self.app.processEvents()
            self.assertEqual(win.state.text(), "REFERENCE")
            win.stage_button.click()
            self.assertEqual(win.state.text(), "HOLD")
            win.matrix.selected.emit(8, 1)
            self.assertGreater(len(win.indices), 1)
            self.assertEqual(win.data.truth[win.indices[0]], 8)
            self.assertEqual(win.data.pred[1][win.indices[0]], 1)
            win.next.click()
            self.assertEqual(win.pos, 1)
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "evidence.json"
                with patch.object(
                    W.QFileDialog,
                    "getSaveFileName",
                    return_value=(str(path), "JSON evidence (*.json)"),
                ):
                    win.export()
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["decision"], "HOLD")
            win.stage_button.click()
            self.assertEqual(win.state.text(), "REFERENCE")
        finally:
            win.close()
            self.app.processEvents()

    def test_dashboard_detects_file_change(self):
        base = Path(__file__).resolve().parents[1] / "examples"
        with (
            TemporaryDirectory() as tmp,
            patch("tracelens.dashboard.book_path", return_value=Path(tmp) / "live.sqlite3"),
        ):
            root = Path(tmp)
            win = Dashboard(root, autostart=False)
            try:
                win.show()
                for i, tab in enumerate(win.tabs):
                    tab.click()
                    self.assertEqual(win.pages.currentIndex(), i)
                self.assertEqual(len(win.tabs), 7)
                file = root / "chosen.json"
                file.write_bytes((base / "approved.model.json").read_bytes())
                watch = win.watch
                watch.registry.register(file, (base / "reference.sha256").read_text())
                watch.refresh()
                for expected in ["Match", "Changed"]:
                    if expected == "Changed":
                        file.write_bytes((base / "candidate.model.json").read_bytes())
                    watch.scan_btn.click()
                    end = time.monotonic() + 5
                    while watch.busy and time.monotonic() < end:
                        self.app.processEvents()
                        time.sleep(0.005)
                    self.assertFalse(watch.busy)
                    self.assertEqual(watch.items[0]["report"]["status"], expected)
                    self.assertEqual(win.feed[0][1:3], ("Model", expected))
                self.assertTrue(watch.has_issue)
                self.assertIn("!", win.tabs[4].text())
            finally:
                win.close()
                self.app.processEvents()

    def test_one_second_baseline_and_skipped_events(self):
        with (
            TemporaryDirectory() as tmp,
            patch("tracelens.dashboard.book_path", return_value=Path(tmp) / "live.sqlite3"),
        ):
            win = Dashboard(Path(tmp), autostart=False)
            try:
                win.show_baseline(0)
                self.assertIn("40s left", win.model_text.text())
                win.show_baseline(39)
                self.assertIn("1s left", win.model_text.text())
                win.show_baseline(40, "BASELINE READY")
                self.assertIn("one-second", win.model_text.text())
                win.nearby.append(("12:00:00", "File", "Added", "sample.txt"))
                win.receive("skipped", None)
                self.assertFalse(win.nearby)
            finally:
                win.close()
                self.app.processEvents()

    def test_all_metrics_fit_at_minimum_width(self):
        from tracelens.performance import Adapter, Disk, Snapshot

        with (
            TemporaryDirectory() as tmp,
            patch("tracelens.dashboard.book_path", return_value=Path(tmp) / "test.sqlite3"),
        ):
            win = Dashboard(Path(tmp), autostart=False)
            try:
                win.resize(860, 560)
                win.show()
                snap = Snapshot(
                    1, 23, "Processor time", None, 690, 1000,
                    {"Disk 0": Disk(12, 5000, 3000)},
                    {"Wi-Fi": Adapter(8e6, 4e6, True)},
                )
                win.receive("performance", ("12:00:00", snap))
                self.app.processEvents()
                viewport = win.pages.widget(0).viewport()
                values = [m.value.text() for m in win.metrics]
                self.assertEqual(values, ["23%", "69%", "12%", "8.0 Mbps"])
                for metric in win.metrics:
                    self.assertTrue(metric.isVisible())
                    corner = metric.mapTo(viewport, metric.rect().bottomRight())
                    self.assertTrue(viewport.rect().contains(corner))
            finally:
                win.close()
                self.app.processEvents()

    def test_history_feed_and_process_details_on_tab_change(self):
        from tracelens.monitor import Collector

        with (
            TemporaryDirectory() as tmp,
            patch("tracelens.dashboard.book_path", return_value=Path(tmp) / "test.sqlite3"),
        ):
            win = Dashboard(Path(tmp), autostart=False)
            try:
                win.worker = Collector(Path(tmp), "test", False)
                entry = ("12:00:01", {"CPU %": 1}, "Typical", 0.2)
                win.receive("summary", (entry, 40, ""))
                self.assertEqual(win.history_table.model().rowCount(), 0)
                win.navigate(3)
                self.assertEqual(win.history_rows, [entry])
                win.log_line("12:00:01", "File", "Added", "sample.txt")
                win.refresh_feed()
                win.navigate(1)
                self.assertTrue(win.worker.details.is_set())
                win.navigate(0)
                self.assertFalse(win.worker.details.is_set())
                self.assertEqual(win.events.model().rows[0][-1], "sample.txt")
                win.search.setText("no-match")
                self.assertEqual(win.events.model().rowCount(), 0)
            finally:
                win.worker = None
                win.close()
                self.app.processEvents()

    def test_evaluation_launch_and_one_second_history(self):
        from tracelens.monitor import PRIMARY
        from tracelens.ui import G

        with (
            TemporaryDirectory() as tmp,
            patch("tracelens.dashboard.book_path", return_value=Path(tmp) / "live.sqlite3"),
            patch.object(G.QDesktopServices, "openUrl", return_value=True) as opener,
            patch.object(W.QFileDialog, "getSaveFileName",
                         return_value=(str(Path(tmp) / "study.html"), "")),
        ):
            win = Dashboard(Path(tmp), autostart=False)
            try:
                win.quality_button.click()
                self.assertTrue(opener.call_args.args[0].toLocalFile().endswith("alert-quality.html"))
                win.history = [("10:30:00", dict.fromkeys(PRIMARY, 2), "Typical", 0.01)]
                win.evaluation_button.click()
                self.assertTrue((Path(tmp) / "study.html").is_file())
                self.assertEqual(opener.call_count, 2)
            finally:
                win.close()
                self.app.processEvents()
