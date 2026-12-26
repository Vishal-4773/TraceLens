"""Reproducible model comparison and isolated file-integrity demonstration."""

import html
import json
import platform
import tempfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
import sklearn
from sklearn.datasets import load_digits
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score
from sklearn.model_selection import train_test_split
from threadpoolctl import threadpool_limits

from .guard import check

SEED = 42
TOLERANCE = 0.02


def summarize(y, pred):
    return {
        "accuracy": float(accuracy_score(y, pred)),
        "macro_f1": float(f1_score(y, pred, average="macro", zero_division=0)),
        "recall_by_digit": recall_score(
            y, pred, labels=np.arange(10), average=None, zero_division=0
        ).tolist(),
        "errors": int(np.sum(pred != y)),
        "confusion": confusion_matrix(y, pred, labels=np.arange(10)).tolist(),
    }


def release_checks(status, reference, candidate):
    return {
        "bytes_match_reference": status == "Match",
        "macro_f1_within_tolerance": candidate + TOLERANCE >= reference,
    }


class Experiment:
    """Train only on the training partition. Never ingest models from outside."""

    def __init__(self):
        X, y = load_digits(return_X_y=True)
        self.training, self.test = train_test_split(
            np.arange(len(y)), test_size=0.25, random_state=SEED, stratify=y
        )
        self.small, _ = train_test_split(
            self.training, train_size=100, random_state=2026, stratify=y[self.training]
        )
        self.images = X[self.test].reshape(-1, 8, 8).astype(int)
        self.truth = y[self.test]
        self.payloads, self.metrics, self.pred, self.probs = [], [], [], []
        # The fixed 0..16 scale comes from the digit data format.
        X = X / 16.0
        # New scikit-learn versions express the same regularization as alpha = 1 / C.
        penalty = {"alpha": 1 / 3} if "alpha" in LogisticRegression().get_params() else {"C": 3.0}
        with threadpool_limits(limits=1):
            for ids in (self.training, self.small):
                model = LogisticRegression(max_iter=1500, solver="lbfgs", **penalty).fit(
                    X[ids], y[ids]
                )
                payload = dict(
                    format="tracelens.digits.v1",
                    pixel_divisor=16,
                    classes=model.classes_.tolist(),
                    coef=model.coef_.tolist(),
                    intercept=model.intercept_.tolist(),
                )
                raw = json.dumps(
                    payload, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode("ascii")
                # Check that the exact generated numeric artifact reproduces predictions.
                own = json.loads(raw)
                logits = X[self.test] @ np.array(own["coef"]).T + own["intercept"]
                e = np.exp(logits - logits.max(axis=1, keepdims=True))
                prob = e / e.sum(axis=1, keepdims=True)
                if not np.allclose(prob, model.predict_proba(X[self.test]), atol=1e-10):
                    raise RuntimeError("Numeric artifact does not reproduce the trained model.")
                predicted = prob.argmax(axis=1)
                self.payloads.append(raw)
                self.probs.append(prob)
                self.pred.append(predicted)
                self.metrics.append(summarize(self.truth, predicted))
        a, b = self.pred
        self.changed = np.flatnonzero(a != b)
        self.regressions = np.flatnonzero((a == self.truth) & (b != self.truth))
        self.fixes = np.flatnonzero((a != self.truth) & (b == self.truth))
        self.other = np.flatnonzero((a != b) & (a != self.truth) & (b != self.truth))
        self.expected = sha256(self.payloads[0]).hexdigest()
        self.candidate_digest = sha256(self.payloads[1]).hexdigest()
        self.workspace = tempfile.TemporaryDirectory(prefix="TraceLens-Lab-")
        self.path = Path(self.workspace.name) / "digit-classifier.model.json"
        self.stage(False)

    def stage(self, candidate=True):
        """Only replace the lab-owned file. Never write through a symlink."""
        with tempfile.NamedTemporaryFile(dir=self.workspace.name, delete=False) as f:
            f.write(self.payloads[int(candidate)])
        Path(f.name).replace(self.path)
        self.staged = candidate
        self.refresh()

    def refresh(self):
        self.integrity = check(self.path, self.expected)
        self.checks = release_checks(
            self.integrity["status"], self.metrics[0]["macro_f1"], self.metrics[1]["macro_f1"]
        )
        self.review = "HOLD" if not all(self.checks.values()) else "PASS"
        if not self.staged and self.integrity["status"] == "Match":
            self.review = "REFERENCE"
        if self.staged and self.integrity["observed"] != self.candidate_digest:
            self.review = "UNVERIFIED"
        if not self.staged and self.integrity["status"] != "Match":
            self.review = "UNVERIFIED"

    def report(self):
        self.refresh()
        return dict(
            schema="tracelens-release-v1",
            created_utc=datetime.now(timezone.utc).isoformat(),
            source="scikit-learn load_digits (UCI), split by image, not writer",
            seed=SEED,
            test_index_sha256=sha256(self.test.astype("<i8").tobytes()).hexdigest(),
            model="multiclass logistic regression, lbfgs, C=3, X/16",
            train_sizes=[len(self.training), len(self.small)],
            candidate_subset_seed=2026,
            test_size=len(self.test),
            reference=self.metrics[0],
            candidate=self.metrics[1],
            changed_predictions=len(self.changed),
            new_errors=len(self.regressions),
            corrected=len(self.fixes),
            changed_both_wrong=len(self.other),
            macro_f1_drop_limit=TOLERANCE,
            measured_file="candidate" if self.staged else "reference",
            integrity=self.integrity,
            candidate_sha256=self.candidate_digest,
            decision=self.review,
            checks=self.checks if self.staged else None,
            versions=dict(
                python=platform.python_version(), sklearn=sklearn.__version__, numpy=np.__version__
            ),
        )

    def close(self):
        self.workspace.cleanup()


def report_html(data):
    """Create an offline, printable report with no external scripts or assets."""
    a, b = data["reference"], data["candidate"]

    def safe(s):
        return html.escape(str(s))

    rows = "".join(
        f"<tr><td>{title}</td><td>{left}</td><td>{right}</td><td>{delta}</td></tr>"
        for title, left, right, delta in [
            ("Training examples", *data["train_sizes"], "Smaller training set"),
            (
                "Accuracy",
                f"{a['accuracy']:.2%}",
                f"{b['accuracy']:.2%}",
                f"{100 * (b['accuracy'] - a['accuracy']):+.2f} pp",
            ),
            (
                "Macro F1",
                f"{a['macro_f1']:.2%}",
                f"{b['macro_f1']:.2%}",
                f"{100 * (b['macro_f1'] - a['macro_f1']):+.2f} pp",
            ),
            ("Errors", a["errors"], b["errors"], f"{b['errors'] - a['errors']:+d}"),
        ]
    )
    recall = "".join(
        f"<tr><td>{i}</td><td>{x:.1%}</td><td>{y:.1%}</td><td>{100 * (y - x):+.1f} pp</td></tr>"
        for i, (x, y) in enumerate(zip(a["recall_by_digit"], b["recall_by_digit"]))
    )
    integrity = data["integrity"]
    state = data["decision"]
    verdict = {
        "REFERENCE": "The reference is staged. The candidate comparison is a preview.",
        "HOLD": "Hold this candidate for review. Check the fingerprint and the macro F1 change below.",
        "PASS": "The candidate passes the two configured checks.",
        "UNVERIFIED": "The measured file could not be linked to the expected demo version. The metrics only describe the two generated models.",
    }[state]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TraceLens | Release review</title><style>
body{{font:16px/1.45 system-ui,sans-serif;background:#f0f5f7;color:#132f44;margin:0}}
main{{background:white;max-width:820px;margin:25px auto;padding:4%}}
header{{background:#102e41;color:#fff;border-radius:14px;padding:22px 28px}}
header b{{color:#96ecd7;letter-spacing:.13em;font-size:13px}}h1{{font-size:30px;margin:8px 0}} h2{{font-size:21px;margin-top:26px}}
p{{margin:8px 0}} code{{display:block;overflow-wrap:anywhere;background:#f2f6f8;padding:7px;font-size:13px}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}td,th{{padding:8px;text-align:left;border-bottom:1px solid #dbe6eb}}
th{{background:#ecf6f4;color:#04695c}}td:last-child{{font-weight:600}}
small{{color:#516b7a}}section{{break-inside:avoid}}@media print{{main{{margin:0;padding:0}}body{{font-size:12px}}header{{border:1px solid #acbec3;color:#102e41}}header b{{color:#00776a}}}}
</style><main><header><b>TRACELENS &nbsp; / &nbsp; RELEASE LAB &nbsp; / &nbsp; {state}</b><h1>Handwritten digit classifier</h1><p>{verdict}</p></header>
<p><small>Run at {safe(data["created_utc"])} · isolated demonstration</small></p>
<section><h2>What changed on {data["test_size"]} held-out images?</h2>
<table><tr><th>Measure</th><th>Reference</th><th>Candidate</th><th>Change</th></tr>{rows}</table>
<p>The two models disagree on <b>{data["changed_predictions"]}</b> images. The candidate made {data["new_errors"]} new errors, corrected {data["corrected"]} errors and changed one wrong answer into another on {data["changed_both_wrong"]} images.</p>
<p>The demo allows a drop of up to {100 * data["macro_f1_drop_limit"]:.0f} percentage points in macro F1. Each digit has equal weight. The abbreviation pp means percentage points.</p></section>
<section><h2>File integrity</h2>
<p>Approved reference SHA-256</p><code>{safe(integrity["expected"])}</code>
<p>Observed SHA-256 for the {safe(data["measured_file"])} · {safe(integrity["status"])}</p><code>{safe(integrity["observed"])}</code>
<p>Approval applies to exact bytes. A different file needs a separate review, even for a planned update. A mismatch alone cannot establish malicious intent.</p></section>
<section><h2>Recall for each true digit</h2><table><tr><th>Digit</th><th>Reference</th><th>Candidate</th><th>Change</th></tr>{recall}</table></section>
<section><h2>How to reproduce the comparison</h2>
<p>Run <b>python -m tracelens.release</b> from the project folder. Both runs use the UCI digits data packaged with scikit-learn. Divide pixels by 16. Hold out 25% of images using a stratified split with seed 42. Fit logistic regression twice with C = 3 and the LBFGS solver. The candidate uses a stratified subset with seed 2026.</p>
<p>The split is by image. Performance on new writers remains unknown. These results measure digit classification. They do not estimate malware detection accuracy.</p>
<small>Python {safe(data["versions"]["python"])} · scikit-learn {safe(data["versions"]["sklearn"])} · NumPy {safe(data["versions"]["numpy"])} · UCI Optical Recognition of Handwritten Digits, E. Alpaydin and C. Kaynak.</small></section></main></html>"""


if __name__ == "__main__":
    run = Experiment()
    try:
        run.stage()
        print(json.dumps(run.report(), indent=2))
    finally:
        run.close()
