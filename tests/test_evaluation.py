import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tracelens import evaluation as ev


class QualityTests(unittest.TestCase):
    def test_strict_threshold_and_unlabeled_rows(self):
        rows = [{"y": label, "score": score} for label, score in
                [(1, -.4), (0, -.2), (1, 0), (0, .05), (None, -.9)]]
        result = ev.measure(rows, 0)
        self.assertEqual([result[k] for k in ("tp", "fp", "fn", "tn")], [1] * 4)
        self.assertEqual(result["precision"], .5)
        self.assertEqual(result["f1"], .5)
        self.assertIsNone(ev.measure([], 0)["precision"])
        self.assertIsNone(ev.measure(rows, -1)["precision"])

    def test_budget_and_evaluation_partitions(self):
        self.assertNotEqual(ev.dataset(145), ev.dataset(310))
        run = ev.benchmark()
        self.assertLessEqual(run["calibration"]["fpr"], .05)
        self.assertEqual(len(run["rows"]), 200)
        self.assertEqual(sum(r["y"] for r in run["rows"]), 40)
        self.assertEqual(ev.measure(run["rows"], run["chosen"]), run["candidate"])
        self.assertEqual(ev.measure(run["rows"], 0), run["default"])
        with self.assertRaises(ValueError):
            ev.calibrate([dict(y=1, score=0)])

    def test_packaged_demo_contains_matching_metrics(self):
        data = json.loads(re.search(r'id="payload">(.*?)</script>', ev.DEMO.read_text(encoding="utf-8"))[1])
        self.assertEqual(ev.measure(data["rows"], data["chosen"]), data["candidate"])
        self.assertEqual(ev.measure(data["rows"], 0), data["default"])
        self.assertEqual(data["train"], 30)

    def test_export_removes_identifiers_and_excludes_learning(self):
        values = dict.fromkeys(ev.PRIMARY, 7)
        rows = [("sensitive-user 10:05:11", values | {"path": "secret"}, "Typical", .23),
                ("sensitive-user 10:05:10", values, "REVIEW", -.03),
                ("earlier", values, "LEARNING", None)]
        result = ev.live(rows)
        self.assertEqual([r["name"] for r in result["rows"]], ["10:05:10", "10:05:11"])
        self.assertTrue(all(r["y"] is None for r in result["rows"]))
        self.assertNotIn("sensitive-user", ev.render(result))
        self.assertNotIn("secret", ev.render(result))
        self.assertNotIn("@@DATA@@", ev.render(result))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.html"
            ev.export_live(path, rows)
            with self.assertRaises(FileExistsError):
                ev.export_live(path, rows)
        with self.assertRaises(ValueError):
            ev.live(rows[2:])

    def test_live_payload_is_bounded_and_escapes_script_boundary(self):
        row = ("00:00:00", dict.fromkeys(ev.PRIMARY, 0), "Typical", .1)
        data = ev.live([row] * 220)
        self.assertEqual(len(data["rows"]), 200)
        data["rows"][0]["name"] = "</script><script>bad"
        self.assertNotIn("</script><script>bad", ev.render(data))
