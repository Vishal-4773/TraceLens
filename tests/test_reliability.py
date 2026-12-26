"""Offline regression checks using temporary profiles and synthetic measurements."""

import json
import os
import sqlite3
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tracelens.dashboard import Dashboard
from tracelens.monitor import PRIMARY, Collector, Store
from tracelens.performance import Snapshot
from tracelens.triage import ReviewBook, margin_text
from tracelens.ui import W
from tracelens.watch import Registry


class ReliabilityTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_history_skips_damaged_entries_and_retains_valid_order(self):
        store = Store(self.root / "test.db")
        self.addCleanup(store.db.close)
        now = datetime(2026, 12, 26, 10, 20, 30, tzinfo=timezone.utc)
        for n in (3, 5):
            store.save("A", PRIMARY, [n] * 5, "Typical", 0.04, None, captured=now)
        good = json.dumps(dict.fromkeys(PRIMARY, 5))
        for ts, payload, margin in [
            ("bad-date", good, 0.04),
            (now.isoformat(), "{}", 0.04),
            (now.isoformat(), "{", 0.04),
            (now.isoformat(), good, "bad"),
            (now.isoformat(), good, -0.1),
            (now.isoformat(), good.replace("5", "1e300"), 0.04),
        ]:
            store.db.execute(
                "INSERT INTO samples(profile,utc,values_json,state,margin) VALUES ('A',?,?,'Typical',?)",
                (ts, payload, margin),
            )
        notes = []
        entries = store.history("A", PRIMARY, notes.append)
        self.assertEqual([entry[1]["CPU %"] for entry in entries], [5, 3])
        self.assertEqual(entries[0][0], now.astimezone().strftime("%d %b  %H:%M:%S"))
        self.assertIn("Skipped 6", notes[0])

    def test_bad_watch_record_is_visible_as_unavailable(self):
        registry = Registry(self.root)
        self.addCleanup(registry.db.close)
        file = self.root / "sample.json"
        file.write_text("{}")
        registry.register(file, "a" * 64)
        for payload in (
            "{",
            "[]",
            '{"status":"Match","observed":12}',
            '{"status":"Match","observed":"' + "b" * 64 + '"}',
        ):
            registry.db.execute("UPDATE models SET report=?", (payload,))
            self.assertEqual(registry.items()[0]["report"]["status"], "Unavailable")

    def test_busy_review_database_is_retried(self):
        collector = Collector(self.root, "A", False)
        collector.book = ReviewBook(self.root / "test.db", "A", PRIMARY)
        with patch.object(
            collector.book, "training", side_effect=[sqlite3.OperationalError("busy"), [[5] * 5]]
        ):
            self.assertEqual(collector.approvals(), [])
            self.assertGreater(collector.review_retry, 0)
            self.assertEqual(collector.approvals(), [[5] * 5])
            self.assertEqual(collector.review_retry, 0)

    def test_tiny_negative_margins_keep_their_sign(self):
        for value in (-0.000000001, -0.000005, -0.0001):
            self.assertLess(float(margin_text(value)), 0)

    def test_default_export_names_are_ignored(self):
        patterns = (Path(__file__).resolve().parents[1] / ".gitignore").read_text().splitlines()
        for export in (
            "Check.json",
            "Decision.json",
            "Activity.json",
            "Local.html",
            "Local.json",
            "Release.html",
            "Release.json",
            "Synthetic.json",
        ):
            self.assertTrue(any(fnmatch("TraceLens_" + export, p) for p in patterns), export)

    def test_queued_samples_group_by_collection_time(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = W.QApplication.instance() or W.QApplication([])
        with patch("tracelens.dashboard.book_path", return_value=self.root / "test.db"):
            win = Dashboard(self.root, autostart=False)
        try:
            for at in (10, 30, 31):
                win.receive(
                    "summary",
                    ((str(at), dict.fromkeys(PRIMARY, 1), "REVIEW", -0.002), 40, "CPU % 1", at),
                )
            self.assertEqual([case.intervals for case in win.cases], [2, 1])
            view = win.comparison
            if view.cpu.findData("utility") < 0:
                view.cpu.addItem("Processor utility", "utility")
            win.receive(
                "performance", ("12:30:05", Snapshot(1, 20, "CPU time", None, 5, 10, {}, {}))
            )
            view.cpu.setCurrentIndex(view.cpu.findData("utility"))
            self.assertIn("Utility unavailable", view.source.text())
            self.assertEqual(len(view.records), 1)
        finally:
            win.close()
            app.processEvents()
