"""Check a candidate artifact and a paired classification benchmark.

The trusted evaluation job must supply a manifest binding the intended file to
the CSV it produced. This tool verifies those bytes and computes paired metrics.
It never loads the model, executes predictions or establishes who made the manifest.
"""

import argparse
import csv
import io
import json
import sys
from hashlib import sha256
from pathlib import Path

from sklearn.metrics import accuracy_score, f1_score, recall_score

from .guard import check, digest_ref

FIELDS = ["id", "truth", "reference", "candidate"]


def read_small(path, limit):
    if not path.is_file():
        raise ValueError("Choose an ordinary local file.")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Input exceeds {limit} bytes.")
    return raw


def benchmark(raw, labels):
    """Read each paired observation once. Reject ambiguous or partial data."""
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, None) != FIELDS:
        raise ValueError("CSV header must be id,truth,reference,candidate.")
    seen = set()
    y, ref, new = [], [], []
    allowed = set(labels)
    for line, row in enumerate(reader, 2):
        if len(row) != 4 or any(not v.strip() or v != v.strip() or len(v) > 128 for v in row):
            raise ValueError(f"Invalid or blank field in record {line}.")
        key, target, a, b = row
        if key in seen or not {target, a, b} <= allowed:
            raise ValueError(f"Duplicate ID or unexpected label in record {line}.")
        seen.add(key)
        if len(seen) > 100000:
            raise ValueError("Maximum 100000 observations.")
        y.append(target)
        ref.append(a)
        new.append(b)
    if set(y) != allowed:
        raise ValueError("Every configured class needs at least one labelled test case.")

    def metrics(pred):
        return dict(
            accuracy=float(accuracy_score(y, pred)),
            macro_f1=float(f1_score(y, pred, labels=labels, average="macro", zero_division=0)),
            recall=recall_score(y, pred, labels=labels, average=None, zero_division=0).tolist(),
        )

    return dict(
        rows=len(y),
        labels=labels,
        reference=metrics(ref),
        candidate=metrics(new),
        new_errors=sum(a == t and b != t for t, a, b in zip(y, ref, new)),
        fixes=sum(a != t and b == t for t, a, b in zip(y, ref, new)),
        disagreements=sum(a != b for a, b in zip(ref, new)),
    )


def evaluate(model, results, manifest, max_drop=0.02):
    raw_manifest = read_small(manifest, 16384)
    meta = json.loads(raw_manifest.decode("utf-8-sig"))
    fields = {"schema", "model_sha256", "predictions_sha256", "labels"}
    if (
        not isinstance(meta, dict)
        or set(meta) != fields
        or meta["schema"] != "tracelens-paired-v1"
        or not all(isinstance(meta[k], str) for k in ("model_sha256", "predictions_sha256"))
    ):
        raise ValueError("Use the tracelens-paired-v1 manifest schema in examples.")
    labels = meta["labels"]
    if (
        not isinstance(labels, list)
        or not 2 <= len(labels) <= 100
        or not all(
            isinstance(x, str) and x.strip() and x == x.strip() and len(x) <= 128 for x in labels
        )
        or len(set(labels)) != len(labels)
    ):
        raise ValueError("Use 2 to 100 distinct class names as strings.")
    if not 0 <= max_drop <= 1:
        raise ValueError("--max-drop must be a fraction from 0 to 1.")
    expected = digest_ref(meta["predictions_sha256"])
    status = check(model, meta["model_sha256"])
    report = {
        "schema": "tracelens-gate-v1",
        "integrity": status,
        "decision": "UNVERIFIED",
        "manifest_sha256": sha256(raw_manifest).hexdigest(),
        "max_macro_f1_drop": max_drop,
    }
    if status["status"] != "Match":
        report["reason"] = "Review the artifact before attributing any metrics to this version."
        return report
    raw = read_small(results, 16 * 1024 * 1024)
    report["predictions_sha256"] = sha256(raw).hexdigest()
    if report["predictions_sha256"] != expected:
        report["reason"] = "The prediction file differs from the trusted record."
        return report
    scores = benchmark(raw, labels)
    report["benchmark"] = scores
    loss = scores["reference"]["macro_f1"] - scores["candidate"]["macro_f1"]
    report["macro_f1_drop"] = loss
    report["decision"] = "HOLD" if loss > max_drop + 1e-12 else "PASS"
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("model", "predictions", "manifest"):
        p.add_argument(arg, type=Path)
    p.add_argument(
        "--max-drop",
        type=float,
        default=0.02,
        help="Allowed macro F1 drop as a fraction, default 0.02",
    )
    args = p.parse_args(argv)
    try:
        report = evaluate(args.model, args.predictions, args.manifest, args.max_drop)
    except (ValueError, OSError, csv.Error, RecursionError) as err:
        report = dict(
            decision="UNVERIFIED",
            reason=type(err).__name__ if isinstance(err, OSError) else str(err),
        )
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "HOLD": 1, "UNVERIFIED": 2}[report["decision"]]


if __name__ == "__main__":
    sys.exit(main())
