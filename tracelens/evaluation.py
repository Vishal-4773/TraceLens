"""Reproducible alert evaluation. Live scoring and policy are never modified."""

import json
import math
import re
from pathlib import Path
from random import Random

from .monitor import BASELINE, PRIMARY, TRAIN, Learner

ROOT = Path(__file__).resolve().parent
DEMO = ROOT.parent / "docs" / "alert-quality.html"
BUDGET = 0.05
GRID = [i / 1000 for i in range(-300, 301)]


def scenario(rng, kind):
    n = rng.randint
    # Labeled, fictional one-second windows. Include benign activity spikes and
    # subtle review cases so workload volume alone cannot determine the label.
    if kind == "Desktop":
        return [n(4, 37), n(46, 68), n(0, 2), n(0, 2), n(0, 4)]
    if kind == "Scheduled backup":
        return [n(20, 56), n(51, 71), n(0, 2), n(0, 2), n(7, 48)]
    if kind == "Software update":
        return [n(22, 65), n(53, 74), n(1, 5), n(1, 4), n(2, 20)]
    if kind == "Unexpected file burst":
        return [n(21, 86), n(53, 81), n(0, 6), n(0, 4), n(9, 92)]
    if kind == "Unexpected app burst":
        return [n(27, 90), n(52, 85), n(4, 19), n(3, 12), n(0, 7)]
    raise ValueError(kind)


def dataset(seed):
    rng = Random(seed)
    rows = []
    for name, count, label in [
        ("Desktop", 144, 0),
        ("Scheduled backup", 10, 0),
        ("Software update", 6, 0),
        ("Unexpected file burst", 20, 1),
        ("Unexpected app burst", 20, 1),
    ]:
        for _ in range(count):
            rows.append(dict(name=name, y=label, x=scenario(rng, name)))
    rng.shuffle(rows)
    return rows


def measure(rows, threshold):
    tp = fp = tn = fn = 0
    for row in rows:
        if row["y"] is None:
            continue
        alert = row["score"] < threshold
        if row["y"] == 1:
            tp += int(alert)
            fn += int(not alert)
        else:
            fp += int(alert)
            tn += int(not alert)

    def ratio(a, b):
        return a / b if b else None

    return dict(
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fn + fp),
        fpr=ratio(fp, fp + tn),
    )


def calibrate(rows):
    """Maximize recall within the calibration false alarm budget."""
    choices = []
    for threshold in GRID:
        result = measure(rows, threshold)
        if result["fpr"] is None or result["recall"] is None:
            raise ValueError("Both classes are required for calibration.")
        if result["fpr"] <= BUDGET:
            choices.append((result["tp"], -result["fp"], -abs(threshold), threshold))
    if not choices:
        raise ValueError("No threshold on the grid satisfies the budget.")
    return max(choices)[-1]


def benchmark():
    rng = Random(57)
    ordinary = [scenario(rng, "Desktop") for _ in range(BASELINE)]
    learner = Learner(PRIMARY, ordinary, lambda _: None)

    def score(rows):
        margins = learner.model.decision_function([row["x"] for row in rows])
        for row, margin in zip(rows, margins):
            row["score"] = float(margin)
        return rows

    validation = score(dataset(145))
    chosen = calibrate(validation)
    test = score(dataset(310))
    return dict(
        demo=True,
        rows=test,
        chosen=chosen,
        calibration=measure(validation, chosen),
        train=TRAIN,
        default=measure(test, 0),
        candidate=measure(test, chosen),
    )


def live(history):
    """Whitelist scored features only. Keep time of day for matching activity notes."""
    rows = []
    for stamp, values, _state, margin in reversed(history[:200]):
        if margin is None or not math.isfinite(margin):
            continue
        x = [values.get(key) for key in PRIMARY]
        if not all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in x):
            continue
        match = re.search(r"\b[0-9]{2}:[0-9]{2}:[0-9]{2}$", stamp)
        rows.append(dict(name=match[0] if match else "Interval", x=x, score=margin, y=None))
    if not rows:
        raise ValueError("Wait for the first scored interval after baseline learning.")
    return dict(demo=False, rows=rows, chosen=0)


def render(data):
    template = (ROOT / "evaluation.html").read_text(encoding="utf-8")
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("@@DATA@@", payload)


def export_live(path, history):
    html = render(live(history))
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(html)


def open_demo(parent):
    from .ui import C, G, W

    if not DEMO.is_file() or not G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(DEMO))):
        W.QMessageBox.information(
            parent, "Alert quality", "Open docs/alert-quality.html in your browser."
        )


if __name__ == "__main__":
    data = benchmark()
    DEMO.write_text(render(data), encoding="utf-8")
    print(json.dumps({k: v for k, v in data.items() if k != "rows"}, indent=2))
