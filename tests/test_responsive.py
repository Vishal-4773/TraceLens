"""Offscreen dashboard interaction tests. Only temporary files and simulated alerts."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tracelens.dashboard import Dashboard
from tracelens.ui import W


class ResponseTests(TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        with patch("tracelens.dashboard.book_path", return_value=root / "test.db"):
            self.win = Dashboard(root, autostart=False)
        self.addCleanup(self.win.close)

    def test_alert_burst_preserves_retention_and_batches_repaint(self):
        win = self.win
        resets = []
        win.def_table.model().modelReset.connect(lambda: resets.append(True))
        for i in range(300):
            win.receive_live("notice", ("00:00:00", f"DEFENDER 1116  Sample {i}"))
        self.assertEqual(resets, [])
        win.tabs[2].click()
        win.flush_updates()
        self.assertEqual(len(resets), 1)
        self.assertEqual(len(win.def_alerts), 200)
        self.assertEqual(win.def_table.model().rows[0][2], "Sample 299")
        self.assertEqual(win.def_table.model().rows[-1][2], "Sample 100")

    def test_selection_follows_same_group_and_open_button(self):
        win = self.win
        win.tabs[2].click()

        def review(n):
            win.receive_live(
                "summary", ((str(n), {"CPU %": 10}, "REVIEW", -0.05), 40, "CPU % 10", n)
            )
            win.flush_updates()

        review(1)
        win.ml_table.selectRow(0)
        self.assertTrue(win.open_selected.isEnabled())
        review(35)
        with patch.object(win, "investigate") as show:
            win.open_selected.click()
            self.assertEqual(show.call_args.args[0].row(), 1)
        win.review_filter.setCurrentIndex(2)
        self.assertFalse(win.open_selected.isEnabled())

    def test_coalescing_preserves_history(self):
        win = self.win
        for i in range(14):
            win.receive_live("summary", ((str(i), {"CPU %": 2}, "Typical", 0.05), 40, "", i))
        win.flush_updates()
        win.tabs[3].click()
        self.assertEqual(len(win.history_rows), 14)
        self.assertEqual(win.history_rows[0][0], "13")

    def test_starting_profile_uses_preloaded_rows(self):
        win = self.win
        with patch("tracelens.triage.ReviewBook") as book:
            win.receive_live("profile_ready", (book, []))
            book.records.assert_not_called()
        with patch.object(win, "details") as panel:
            win.tabs[2].click()
            win.show_timings()
            self.assertIn("Alerts", panel.call_args.args[1])
