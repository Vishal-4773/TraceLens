"""Run python -m unittest discover -s tests -v from the project folder."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tracelens import gate, guard
from tracelens.release import Experiment, release_checks, report_html
from tracelens.watch import Registry

SAMPLES = Path(__file__).resolve().parents[1] / "examples"


def fixture(tag):
    return [SAMPLES / (tag + "." + ext) for ext in ("model.json", "csv", "manifest.json")]


class FileTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "private-name.bin"
        self.path.write_bytes(b"abc")
        self.expected = hashlib.sha256(b"abc").hexdigest()

    def test_cli_status_codes_and_private_paths(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            args = [str(self.path), "--expected", self.expected.upper()]
            self.assertEqual(guard.main(args), 0)
            self.path.write_bytes(b"different")
            self.assertEqual(guard.main(args), 1)
            self.path.unlink()
            self.assertEqual(guard.main(args), 2)
        self.assertNotIn(self.path.name, out.getvalue())

    def test_reject_short_digest_and_directory(self):
        with self.assertRaises(ValueError):
            guard.check(self.path, "123")
        self.assertEqual(guard.check(self.root, self.expected)["status"], "Unavailable")

    def test_stop_large_and_cancelled_inputs(self):
        with patch.object(guard, "MAX_BYTES", 2):
            self.assertEqual(guard.check(self.path, self.expected)["status"], "Unavailable")
        with self.assertRaises(InterruptedError):
            guard.check(self.path, self.expected, lambda: True)

    def test_changed_during_scan_is_not_a_match(self):
        def mutate():
            if self.path.stat().st_size == 3:
                with self.path.open("ab") as f:
                    f.write(b"extra")
            return False

        self.assertEqual(guard.check(self.path, self.expected, mutate)["status"], "Unavailable")

    def test_registry_redacts_and_deduplicates(self):
        db = Registry(self.root)
        self.addCleanup(db.db.close)
        db.register(self.path, self.expected)
        for payload, changed in [(b"abc", True), (b"abc", False), (b"xyz", True)]:
            self.path.write_bytes(payload)
            item = db.items()[0]
            self.assertEqual(db.update(item, guard.check(item["path"], item["expected"])), changed)
        self.path.unlink()
        db.update(db.items()[0], guard.check(self.path, self.expected))
        evidence = db.evidence(db.items()[0])
        self.assertEqual(
            [row["status"] for row in evidence["changes_latest_first"]],
            ["Missing", "Changed", "Match"],
        )
        self.assertNotIn(self.path.name, json.dumps(evidence))
        self.path.write_bytes(b"present")
        db.remove(item["id"])
        self.assertEqual(db.items(), [])
        self.assertEqual(self.path.read_bytes(), b"present")


class BenchmarkTests(TestCase):
    def test_full_decisions(self):
        for tag, expected in [("approved", "PASS"), ("candidate", "HOLD")]:
            report = gate.evaluate(*fixture(tag))
            self.assertEqual(report["decision"], expected)
            self.assertEqual(report["integrity"]["status"], "Match")
            self.assertEqual(report["benchmark"]["rows"], 450)
        self.assertEqual(report["benchmark"]["new_errors"], 39)
        self.assertEqual(report["benchmark"]["fixes"], 2)
        self.assertAlmostEqual(report["macro_f1_drop"], 0.083942, places=5)

    def test_swap_prevents_attributing_scores(self):
        model, csv, manifest = fixture("candidate")
        other, other_csv, _ = fixture("approved")
        for model_path, rows in [(other, csv), (model, other_csv)]:
            report = gate.evaluate(model_path, rows, manifest)
            self.assertEqual(report["decision"], "UNVERIFIED")
            self.assertNotIn("benchmark", report)

    def test_malformed_rows_and_lost_class(self):
        header = b"id,truth,reference,candidate\n"
        for rows in [b"0,a,a,a\n0,b,a,b", b"1,a,b,b", b"0,a,a,b\n2,b,c,b", b"1,a,,a\n2,b,b,a"]:
            with self.assertRaises(ValueError):
                gate.benchmark(header + rows, ["a", "b"])
        with self.assertRaises(ValueError):
            gate.evaluate(*fixture("candidate"), max_drop=float("nan"))

    def test_non_numeric_label_support(self):
        raw = b"id,truth,reference,candidate\na,cat,cat,dog\nb,dog,cat,dog\n"
        metrics = gate.benchmark(raw, ["cat", "dog"])
        self.assertEqual((metrics["new_errors"], metrics["fixes"]), (1, 1))

    def test_gate_exit_codes(self):
        approved, candidate = fixture("approved"), fixture("candidate")
        with contextlib.redirect_stdout(io.StringIO()):
            for args, code in [(approved, 0), (candidate, 1), ([approved[0], *candidate[1:]], 2)]:
                self.assertEqual(gate.main(list(map(str, args))), code)


class LabTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_data = Experiment()
        cls.addClassCleanup(cls.run_data.close)

    def test_evaluation_split_and_disagreements(self):
        d = self.run_data
        self.assertTrue(set(d.small) < set(d.training))
        self.assertFalse(set(d.test) & set(d.training))
        self.assertEqual((len(d.test), len(d.training), len(d.small)), (450, 1347, 100))
        self.assertEqual(set(d.changed), set(d.regressions) | set(d.fixes) | set(d.other))
        self.assertEqual(
            d.metrics[1]["errors"] - d.metrics[0]["errors"], len(d.regressions) - len(d.fixes)
        )
        self.assertGreater(d.metrics[0]["macro_f1"], d.metrics[1]["macro_f1"] + 0.02)

    def test_artifact_state_and_restore(self):
        d = self.run_data
        d.stage(False)
        self.assertEqual(d.review, "REFERENCE")
        d.stage()
        self.assertEqual(d.review, "HOLD")
        self.assertIn("HOLD", report_html(d.report()))
        self.assertEqual(d.integrity["observed"], d.candidate_digest)
        d.path.write_bytes(b"unexpected")
        self.assertEqual(d.report()["decision"], "UNVERIFIED")
        d.stage(False)
        self.assertEqual(d.path.read_bytes(), d.payloads[0])

    def test_independent_conditions(self):
        self.assertTrue(all(release_checks("Match", 0.9, 0.88).values()))
        self.assertFalse(all(release_checks("Changed", 0.9, 0.97).values()))
        self.assertFalse(all(release_checks("Match", 0.9, 0.85).values()))
