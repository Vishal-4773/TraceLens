import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from tracelens.insights import QUESTIONS, Resources, answer, tcp_counts, topic
from tracelens.monitor import PRIMARY, Store

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class Insights(TestCase):
    def test_questions(self):
        for k, phrases in QUESTIONS.items():
            for q in phrases:
                self.assertEqual(topic(q), k, q)
        self.assertEqual(topic("open a program"), "help")

    def test_explain(self):
        for lang in range(3):
            result = answer(
                "slow",
                lang,
                [("Editor", 1, 4, 2**30, None, None)],
                {"ram": 85, "cpu": 13},
                None,
                0,
                [],
            )
            self.assertIn("85%", result)
            self.assertIn("Editor", result)
            self.assertIn("1,024", result)

    def test_unavailable(self):
        self.assertIn(
            "unavailable", answer("net", 0, [("Editor", 1, 4, 100, None, None)], {}, None, 0, [])
        )
        self.assertIn("Waiting", answer("slow", 0, [], {}, None, 0, None))

    def test_tcp(self):
        with patch(
            "tracelens.insights.psutil.net_connections",
            return_value=[
                NS(status="ESTABLISHED", pid=3),
                NS(status="LISTEN", pid=3),
                NS(status="ESTABLISHED", pid=None),
            ],
        ):
            self.assertEqual(tcp_counts(), {3: 1})
        with patch("tracelens.insights.psutil.net_connections", side_effect=PermissionError):
            self.assertIsNone(tcp_counts())

    def test_aggregate(self):
        sample = Resources()
        sample.cores = 2
        d = dict(
            name="Example",
            create_time=123,
            memory_info=NS(rss=300),
            cpu_times=NS(user=3, system=1),
            io_counters=NS(read_bytes=5, write_bytes=10),
        )
        proc = NS(pid=1, as_dict=lambda **kw: d.copy())
        with (
            patch("tracelens.insights.psutil.pids", return_value=[1]),
            patch("tracelens.insights.psutil.Process", return_value=proc),
            patch("tracelens.insights.tcp_counts", return_value={1: 3}),
            patch("tracelens.insights.startup_items", side_effect=[[], [("User", "New")]]),
        ):
            self.assertIsNone(sample.sample(1)["rows"][0][2])
            d["cpu_times"].user += 1
            d["io_counters"].read_bytes += 20
            self.assertEqual(sample.sample(3)["rows"][0], ("Example", 1, 25, 300, 10, 3))
            d["create_time"] = 999
            self.assertIsNone(sample.sample(5)["rows"][0][2])
            self.assertEqual(sample.sample(63)["changes"], [("User", "New")])

    def test_daily(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            try:
                start = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
                for j in range(33):
                    store.save(
                        "p",
                        PRIMARY,
                        [5, 80, 2, 3, 5],
                        "Learning",
                        None,
                        None,
                        captured=start + timedelta(days=j),
                    )
                store.save(
                    "p",
                    PRIMARY,
                    [25, 70, 2, 3, 2],
                    "REVIEW",
                    -0.01,
                    None,
                    captured=start + timedelta(days=32),
                )
                self.assertEqual(store.daily("q"), [])
                self.assertEqual(len(store.daily("p")), 30)
                item = store.daily("p")[0]
                self.assertEqual(
                    [
                        item[k]
                        for k in ("samples", "scored", "flagged", "cpu_avg", "ram_avg", "changes")
                    ],
                    [2, 1, 1, 15, 75, 7],
                )
                self.assertEqual(
                    store.db.execute("SELECT COUNT(*) FROM daily_v2").fetchone()[0], 30
                )
            finally:
                store.db.close()

    def test_notifications(self):
        from tracelens.assistant import Notices

        n = Notices(None)
        n.tray = Mock()
        n.send("a", "one", "first")
        n.tray.showMessage.assert_not_called()
        n.enabled = True
        n.send("a", "one", "first")
        n.send("a", "one", "first")
        self.assertEqual(n.tray.showMessage.call_count, 1)

    def test_ui(self):
        from tracelens.dashboard import Dashboard
        from tracelens.ui import STYLE, W

        app = W.QApplication.instance() or W.QApplication([])
        app.setStyleSheet(STYLE)
        with TemporaryDirectory() as folder:
            w = Dashboard(Path(folder), autostart=False)
            try:
                w.show()
                w.tabs[6].click()
                w.receive(
                    "resources",
                    dict(
                        stamp="12:01",
                        rows=[("example.exe", 1, 2, 10000, None, 1)],
                        startup=[],
                        changes=[],
                    ),
                )
                for i in range(3):
                    w.guide.locale.setCurrentIndex(i)
                    w.guide.quick["ram"].click()
                    self.assertIn("example.exe", w.guide.response.text())
                w.dark.click()
                self.assertTrue(app.property("night"))
                w.dark.click()
                w.security_event("Test", "First")
                with patch.object(
                    w, "details", side_effect=lambda *_: w.security_event("Another", "New")
                ):
                    w.show_security()
                self.assertEqual(len(w.security_log), 1)
                w.guide.section.setCurrentIndex(2)
                day = dict(
                    date="2026-01-01",
                    samples=4,
                    scored=2,
                    flagged=1,
                    cpu_avg=20,
                    ram_avg=70,
                    changes=3,
                )
                w.receive("days", [day])
                out = Path(folder) / "report.json"
                with patch.object(
                    W.QFileDialog, "getSaveFileName", return_value=(str(out), "JSON")
                ):
                    w.guide.export_day()
                self.assertEqual(json.loads(out.read_text())["summary"], day)
                self.assertNotIn("example.exe", out.read_text())
            finally:
                w.close()
                app.processEvents()
