"""Rebuild both paired evaluation fixtures in a new folder. Run with -m examples.make_demo."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from tracelens.release import Experiment, report_html


def generate(output):
    output.mkdir(parents=True, exist_ok=False)
    exp = Experiment()
    try:
        exp.stage(True)
        d = exp.report()
        (output / "reference.sha256").write_bytes((exp.expected + "\n").encode("ascii"))
        (output / "release-review.html").write_bytes(report_html(d).encode("utf8"))
        (output / "release-evidence.json").write_bytes(json.dumps(d, indent=2).encode("utf8"))
        for j, tag in enumerate(("approved", "candidate")):
            (output / f"{tag}.model.json").write_bytes(exp.payloads[j])
            rows = zip(exp.test, exp.truth, exp.pred[0], exp.pred[j])
            records = "id,truth,reference,candidate\n" + "".join(
                f"{i},{y},{a},{b}\n" for i, y, a, b in rows
            )
            raw = records.encode("ascii")
            (output / f"{tag}.csv").write_bytes(raw)
            manifest = dict(
                schema="tracelens-paired-v1",
                model_sha256=sha256(exp.payloads[j]).hexdigest(),
                predictions_sha256=sha256(raw).hexdigest(),
                labels=list("0123456789"),
            )
            (output / f"{tag}.manifest.json").write_bytes(
                json.dumps(manifest, indent=2).encode("ascii")
            )
    finally:
        exp.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory to create")
    generate(parser.parse_args().directory)
