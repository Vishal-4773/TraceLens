from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tracelens.monitor import (
    PRIMARY,
    WINDOW,
    Learner,
    Store,
    folder_diff,
    folder_state,
    make_features,
    profile_id,
    windows_message,
)


class MonitoringTests(TestCase):
    def test_real_folder_ignores_nested_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "child").mkdir()
            (root / "child" / "nested").write_text("x")
            item = root / "ticket"
            item.write_text("a")
            before = folder_state(root)
            self.assertEqual(list(before), ["ticket"])
            item.write_text("longer")
            (root / "new").write_text("b")
            diff = folder_diff(before, folder_state(root))
            self.assertEqual(diff["FILE CHANGED"], {"ticket"})
            self.assertEqual(diff["FILE ADDED"], {"new"})
            item.unlink()
            self.assertEqual(folder_diff(before, folder_state(root))["FILE REMOVED"], {"ticket"})

    def test_counter_reset_and_sampling_gap(self):
        before = {"disk": (0, 10)}
        after = {"disk": (10240, 2058)}

        def row(a, b, elapsed):
            return make_features(1, 10, Counter(), a, b, ["disk"], elapsed)

        self.assertEqual(WINDOW, 1)
        self.assertEqual(row(before, after, 1)[-2:], [10.0, 2.0])
        self.assertEqual(row(before, after, 1.25)[-2], 8.0)
        for a, b, dt in [(after, before, 1), (before, after, 10), ({}, after, 1),
                          (before, after, 0.7), (before, after, 1.4)]:
            with self.assertRaises(ValueError):
                row(a, b, dt)

    def test_frozen_baseline_requires_variation(self):
        notes = []
        model = Learner(PRIMARY, [[1] * 5 for _ in range(40)], notes.append)
        self.assertIsNone(model.model)
        model = Learner(PRIMARY, [], notes.append)
        for n in range(40):
            state, _ = model.observe([n, 20, n % 3, 0, 0])
        self.assertEqual(state, "BASELINE READY")
        before = list(model.rows)
        state, score = model.observe([92, 60, 10, 2, 30])
        self.assertEqual(state, "REVIEW" if score < 0 else "Typical")
        self.assertEqual(before, model.rows)
        self.assertIn("/10", notes[-1])

    def test_profiles_and_store(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = Store(root / "metrics.sqlite3")
            try:
                key = profile_id("demo", root, PRIMARY)
                with patch("tracelens.monitor.WINDOW", 10):
                    old_key = profile_id("demo", root, PRIMARY)
                self.assertNotEqual(old_key, key)
                db.save(key, PRIMARY, [1] * 5, "Learning", None, [[1] * 5])
                self.assertEqual(db.load(old_key, 5), [])
                self.assertEqual(db.load(key, 5), [[1] * 5])
                self.assertEqual(len(db.recent(key)), 1)
                self.assertEqual(db.load(profile_id("other", root, PRIMARY), 5), [])
                with self.assertRaises(ValueError):
                    db.load(key, 7)
            finally:
                db.db.close()

    def test_synthetic_event_provider_and_scope(self):
        def xml(source, event, **data):
            parts = "".join(f'<Data Name="{k}">{v}</Data>' for k, v in data.items())
            return (
                f'<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">'
                f'<System><Provider Name="{source}"/><EventID>{event}</EventID></System>'
                f"<EventData>{parts}</EventData></Event>"
            )

        folder = r"C:\TraceLab"
        self.assertIn(
            "Detection", windows_message(xml("Microsoft-Windows-Windows Defender", 1116), folder)
        )
        self.assertIn("11707", windows_message(xml("MsiInstaller", 11707), folder))
        self.assertIsNone(windows_message(xml("Unrelated", 1116), folder))
        event = xml(
            "Microsoft-Windows-Security-Auditing",
            4663,
            ObjectName=folder + r"\one.txt",
            ObjectType="File",
            AccessMask="0x1",
            ProcessName=r"C:\Windows\notepad.exe",
        )
        self.assertIn("notepad.exe used read/list on one.txt", windows_message(event, folder))
        self.assertIsNone(windows_message(event, r"C:\Other"))

    def test_light_process_snapshot_preserves_process_identity(self):
        from types import SimpleNamespace

        from tracelens.monitor import processes

        def mocked(columns, ad_value=None):
            fields = dict(pid=82, name="sample", create_time=2, ppid=4,
                          memory_info=SimpleNamespace(rss=200), status="running",
                          cpu_times=SimpleNamespace(user=1, system=1))
            return [SimpleNamespace(info={c: fields[c] for c in columns})]

        with patch("tracelens.monitor.psutil.process_iter", mocked):
            light = processes(False)
            full = processes(True)
        self.assertEqual(light.keys(), full.keys())
        self.assertEqual(light[(82, 2)][0], "sample")
        self.assertIsNone(light[(82, 2)][2])
        self.assertEqual(full[(82, 2)][2], 200)
