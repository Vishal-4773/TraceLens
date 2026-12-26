"""Exercise the live model without real user data or Windows hooks."""

import os
from collections import deque
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tracelens.dashboard import Dashboard
from tracelens.investigation import Case, Investigation
from tracelens.monitor import LiveLearner, Store
from tracelens.triage import ReviewBook, add_case, priority
from tracelens.ui import W


def activity(stamp="06:09:46", score=-0.0934, category="disk read", x=50):
    return Case(
        stamp, score, category + " KiB/s", {"CPU %": x}, [("now", "App", "Started", "private.exe")]
    )


def learner(extra=()):
    return LiveLearner(["CPU %"], [[n] for n in range(40)], lambda msg: None, extra, [])


class LearningTests(TestCase):
    def test_stages_check_rows_and_revoke(self):
        for stage in (30, 100, 200, 300):
            model = learner([[i / 1000] for i in range(stage - 30)])
            self.assertEqual(len(model.fitted_rows), stage)
            self.assertFalse(any(row in model.fitted_rows for row in model.rows[30:]))
        original = model.model.decision_function([[19]])[0]
        model.adapt([[92]])
        self.assertIn([92], model.fitted_rows)
        model.adapt([])
        self.assertNotIn([92], model.fitted_rows)
        self.assertAlmostEqual(model.model.decision_function([[19]])[0], original)
        model.observe([19.2])
        self.assertIsNone(model.pending)

    def test_automatic_growth_only_takes_typical(self):
        model = learner()
        with patch.object(model.model, "decision_function", return_value=[-0.0001]):
            self.assertEqual(model.observe([55])[0], "REVIEW")
            self.assertIsNone(model.pending)
        with patch.object(model.model, "decision_function", return_value=[0.12]):
            model.observe([41], grow=False)
            self.assertIsNone(model.pending)
            for _ in range(9):
                model.observe([44])
        self.assertEqual(model.extra, [[44]] * 5)

    def test_cross_milestone_and_reload(self):
        model = learner([[n / 10] for n in range(69)])
        self.assertEqual(model.stage, 30)
        with patch.object(model.model, "decision_function", return_value=[0.12]):
            model.observe([12.5])
        self.assertEqual(model.stage, 100)
        self.assertEqual(len(model.fitted_rows), 100)
        with TemporaryDirectory() as t:
            path = Path(t) / "live.db"
            db = Store(path)
            try:
                for pos, vector in enumerate(model.extra, 1):
                    db.save("A", model.names, vector, "Typical", 0.12, model.rows, (pos, vector))
            finally:
                db.db.close()
            new = Store(path)
            try:
                self.assertEqual(new.load("A", 1), model.rows)
                self.assertEqual(new.extra("A", 1), model.extra)
                self.assertEqual(new.extra("B", 1), [])
            finally:
                new.db.close()


class ReviewTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "reviews.db"
        self.book = ReviewBook(self.path, "A", ["CPU %"])

    def test_labels_persist_and_revoke_without_storing_events(self):
        case = activity()
        case.feedback = "Expected"
        self.book.save(case)
        self.assertEqual(self.book.training(), [])
        case.approved = True
        self.book.save(case)
        restarted = ReviewBook(self.path, "A", ["CPU %"])
        self.assertEqual(restarted.training(), [[50]])
        self.assertEqual(ReviewBook(self.path, "B", ["CPU %"]).records(), [])
        self.assertNotIn(b"private.exe", self.path.read_bytes())
        case.feedback = "Unexpected"
        restarted.save(case)
        self.assertEqual(self.book.training(), [])
        self.assertFalse(self.book.records()[0]["approved"])
        case.feedback = "Unreviewed"
        restarted.save(case)
        self.assertEqual(self.book.records(), [])

    def test_disallow_demo_and_invalid_measurements(self):
        for case in (replace(activity(), synthetic=True), activity(x=float("nan")), activity(x=-1)):
            with self.assertRaises(ValueError):
                self.book.save(case)

    def test_broken_record_cannot_hide_valid_reviews(self):
        import sqlite3
        from contextlib import closing

        self.book.save(replace(activity(), feedback="Expected", approved=True))
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                "INSERT INTO reviews(profile,uid,label,approved,payload) VALUES(?,?,?,?,?)",
                ("A", "fault", "Expected", 1, "{}"),
            )
        self.assertEqual(self.book.training(), [[50]])

    def test_cap_and_preserve_approvals(self):
        with patch("tracelens.triage.MAX_APPROVED", 1), patch("tracelens.triage.MAX_SAVED", 2):
            first = replace(activity(), feedback="Expected", approved=True)
            self.book.save(first)
            with self.assertRaises(ValueError):
                self.book.save(replace(activity(), feedback="Expected", approved=True))
            for i in range(3):
                self.book.save(replace(activity(x=i), feedback="Uncertain"))
            self.assertEqual(len(self.book.records()), 2)
            self.assertEqual(self.book.training(), [[50]])

    def test_priority_uses_most_unusual_interval(self):
        self.assertEqual([priority(x) for x in (-0.08, -0.02, -0.0001)], ["High", "Medium", "Low"])
        groups = deque()
        add_case(groups, activity("a", -0.001), 0)
        add_case(groups, activity("b", -0.01, "sent"), 2)
        peak, fresh = add_case(groups, activity("c", -0.1, "disk write", 80), 10)
        self.assertFalse(fresh)
        self.assertEqual((peak.first_stamp, peak.stamp, peak.intervals), ("a", "c", 2))
        self.assertEqual(peak.features, {"CPU %": 80})
        add_case(groups, activity("d", -0.02), 11)
        self.assertEqual((peak.stamp, peak.last_stamp), ("c", "d"))
        self.assertEqual(len(groups), 2)
        self.assertTrue(add_case(groups, activity(), 22)[1])

    def test_group_duration_and_closed_group(self):
        groups = deque()
        for n in range(0, 61, 5):
            add_case(groups, activity(), n)
        self.assertEqual(len(groups), 1)
        self.assertTrue(add_case(groups, activity(), 61)[1])
        groups[0].closed = True
        self.assertTrue(add_case(groups, activity(), 62)[1])
        self.assertTrue(add_case(groups, activity(category="unknown"), 63)[1])

    def test_dashboard_review_then_reopen_and_revoke(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = W.QApplication.instance() or W.QApplication([])
        with patch("tracelens.dashboard.book_path", return_value=self.path.with_name("live.db")):
            win = Dashboard(self.path.parent, autostart=False)
        try:
            win.receive("profile", self.book)
            win.receive("growth", (155, 100, 0))
            for i in range(2):
                win.receive("summary", ((str(i), {"CPU %": 70}, "REVIEW", -0.05), 40, "disk read"))
            self.assertEqual(len(win.cases), 1)
            self.assertEqual(win.cases[0].intervals, 2)
            self.assertIn("155/300", win.model_text.text())
            win.note("now", "DEFENDER 1116  Synthetic event")
            self.assertEqual(win.tabs[2].text(), "Alerts  2")

            def approve(dialog):
                self.assertFalse(dialog.learn.isEnabled())
                dialog.choice.setCurrentText("Expected")
                dialog.learn.setChecked(True)
                return W.QDialog.DialogCode.Accepted

            with patch.object(Investigation, "exec", approve):
                win.investigate(win.ml_table.model().index(0, 0))
            self.assertEqual(win.tabs[2].text(), "Alerts  1")
            self.assertEqual(self.book.training(), [[70]])
            win.review_filter.setCurrentText("Saved reviews")
            self.assertTrue(win.visible_cases[0].archived)

            def revoke(dialog):
                dialog.choice.setCurrentText("Uncertain")
                self.assertFalse(dialog.learn.isChecked())
                return W.QDialog.DialogCode.Accepted

            with patch.object(Investigation, "exec", revoke):
                win.investigate(win.ml_table.model().index(0, 0))
            self.assertEqual(self.book.training(), [])
            self.assertEqual(win.cases[0].feedback, "Uncertain")
        finally:
            win.close()
            app.processEvents()
