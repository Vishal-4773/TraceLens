"""UI presentation tests. No actual Windows events are generated."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tracelens.dashboard import Dashboard
from tracelens.ui import W


class QueueTests(TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        with patch("tracelens.dashboard.book_path", return_value=root / "fake.db"):
            self.win = Dashboard(root, autostart=False)
        self.addCleanup(self.win.close)

    def submit(self, n, score, family):
        self.win.receive("summary", ((str(n), {}, "REVIEW", score), 40, family, n))

    def test_replay(self):
        w = self.win
        self.submit(0, -0.0102, "disk read KiB/s 270176")
        self.submit(106, -0.0031, "received KiB/s 76.194")
        self.submit(131, -0.01, "disk read KiB/s 12345")
        self.submit(132, -0.1633, "disk read KiB/s 20977.4")
        self.assertEqual(w.tabs[2].text(), "Alerts  1")
        self.assertEqual([(c.score, c.intervals) for c in w.visible_cases], [(-0.1633, 2)])
        self.assertEqual(len(w.history), 4)
        for name, count in [
            ("Single lows", 2),
            ("Unreviewed", 3),
            ("Session groups", 3),
            ("Review queue", 1),
        ]:
            w.review_filter.setCurrentText(name)
            self.assertEqual(len(w.visible_cases), count)
            self.assertEqual(w.tabs[2].text(), "Alerts  1")

    def test_repeat_and_medium_boundary(self):
        w = self.win
        self.submit(0, -0.01999, "CPU % 80")
        self.assertFalse(w.visible_cases)
        self.submit(10, -0.001, "CPU % 43")
        self.assertEqual(w.visible_cases[0].intervals, 2)
        self.submit(21, -0.02, "CPU % 42")
        self.assertEqual(len(w.visible_cases), 2)
        self.submit(35, -0.08, "CPU % 40")
        self.assertEqual(len(w.visible_cases), 3)
        self.submit(46, -0.001, "CPU % 40")
        self.assertEqual(len(w.visible_cases), 3)
        w.review_filter.setCurrentText("Single lows")
        self.assertEqual(len(w.visible_cases), 1)
        w.visible_cases[0].feedback = "Expected"
        w.refresh_alerts()
        self.assertFalse(w.visible_cases)

    def test_no_data_vs_disconnected(self):
        w = self.win
        w.started = True
        w.show_log_state()
        self.assertEqual(w.def_count.text(), "Unavailable")
        self.assertNotIn("0", w.def_link.text())
        w.channels = ("Defender",)
        w.show_log_state()
        self.assertIn("Listening", w.def_count.text())
        self.assertIn("0 shown", w.def_count.text())
        self.assertFalse(w.def_empty.isHidden())
        self.submit(1, -0.003, "RAM % 89")
        w.note("11:39", "DEFENDER 1116  Synthetic example")
        self.assertEqual(w.tabs[2].text(), "Alerts  1")
        self.assertFalse(w.def_table.isHidden())
        self.assertTrue(w.def_empty.isHidden())
        w.channels = ()
        w.show_log_state()
        self.assertIn("Unavailable", w.def_count.text())
        self.assertIn("1 shown", w.def_count.text())
        w.stopped()
        self.assertIn("Paused", w.def_count.text())

    def test_help_languages(self):
        w = self.win
        for lang, word in enumerate(("listens", "ઘટનાઓ", "घटनाएँ")):
            w.guide.locale.setCurrentIndex(lang)
            with patch.object(w, "details") as pop:
                w.log_help.click()
                text = pop.call_args.args[1]
                self.assertIn(word, text)
                self.assertIn("1116", text)
                self.assertIn("SmartScreen", text)
