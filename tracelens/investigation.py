"""Grouped ML investigations, optional redacted export and an isolated exercise."""

import json
from collections import Counter
from dataclasses import dataclass, field
from random import Random
from uuid import uuid4

from .monitor import PRIMARY, Learner
from .triage import LABELS, margin_text, priority
from .ui import (
    INK,
    MUTED,
    ORANGE,
    TEAL,
    Choice,
    W,
    button,
    event_color,
    label,
    layout,
    line,
    table,
    tone,
)


@dataclass
class Case:
    stamp: str
    score: float
    context: str
    features: dict
    events: list
    synthetic: bool = False
    feedback: str = "Unreviewed"

    uid: str = field(default_factory=lambda: uuid4().hex)
    approved: bool = False
    intervals: int = 1
    first_stamp: str = ""
    last_stamp: str = ""
    first_seen: float = 0.0
    last_seen: float = 0.0
    closed: bool = False
    archived: bool = False

    def evidence(self):
        return {
            "schema": "tracelens-activity-v1",
            "interval_end": self.stamp,
            "group_first": self.first_stamp or self.stamp,
            "group_latest": self.last_stamp or self.stamp,
            "flagged_intervals": self.intervals,
            "priority": priority(self.score),
            "learning_requested": self.approved,
            "archived": self.archived,
            "synthetic": self.synthetic,
            "model": "Isolation Forest",
            "margin": self.score,
            "features": self.features,
            "context": self.context,
            "review": self.feedback,
            "visible_events_by_source": dict(Counter(row[1] for row in self.events)),
            "scope": "Nearby event counts only. Correlation does not establish cause.",
        }


def exercise():
    rng = Random(23)
    train = [
        [
            rng.randrange(5, 31),
            rng.randrange(52, 65),
            rng.randrange(3),
            rng.randrange(3),
            rng.randrange(5),
        ]
        for _ in range(40)
    ]
    model = Learner(PRIMARY, train, lambda _s: None)
    sample = [82, 76, 8, 7, 205]
    _, score = model.observe(sample)
    return Case(
        "Demo   /   10 seconds",
        score,
        model.context(sample),
        dict(zip(PRIMARY, sample)),
        [
            ("00:01", "App", "Started", "Backup tool"),
            ("00:03", "File", "Added", "First batch of project documents"),
            ("00:06", "File", "Changed", "Backup index"),
            ("00:09", "App", "Exited", "Backup tool"),
        ],
        True,
    )


class Investigation(W.QDialog):
    def __init__(self, case, parent=None):
        super().__init__(parent)
        self.case = case
        self.setWindowTitle("TraceLens  /  Activity investigation")
        self.resize(850, 550)
        self.setMinimumSize(720, 460)
        self.setObjectName("Root")
        box = layout(self, margin=22, gap=13)
        top = line(box)
        top.addWidget(label("Activity investigation", 22, INK, 700))
        top.addStretch()
        badge = label(
            "SYNTHETIC DEMO"
            if case.synthetic
            else ("SAVED REVIEW" if case.archived else "SESSION EVIDENCE")
        )
        tone(badge, ORANGE, "#fff0db") if case.synthetic else tone(badge, TEAL, "#e2f6ef")
        top.addWidget(badge)
        box.addWidget(
            label(
                f"{priority(case.score)} priority   /   {case.intervals} flagged   /   Peak {margin_text(case.score)} at {case.stamp}",
                14,
                INK,
                600,
            )
        )
        box.addWidget(label(case.context or "No variable baseline columns.", 14, TEAL, 600, True))
        box.addWidget(
            label(
                "A negative score asks for review. The comparisons above show differences from typical values. They cannot determine which event caused an alert.",
                13,
                MUTED,
                400,
                True,
            )
        )
        if case.intervals > 1:
            box.addWidget(
                label(
                    f"First flagged   {case.first_stamp}      Latest   {case.last_stamp}", 12, MUTED
                )
            )
        if case.archived or not case.events:
            rows = table(["Measurement", "Value at peak"], [220, 0])
            rows.model().put([(k, f"{v:g}") for k, v in case.features.items()])
        else:
            rows = table(["Time", "Source", "Event", "Details"], [90, 100, 138, 0], event_color)
            rows.model().put(case.events)
        box.addWidget(rows, 1)
        box.addWidget(
            label(
                "This example is a planned backup. A harmless workload can trigger an alert."
                if case.synthetic
                else "Saved summaries omit individual events, file names and process names."
                if case.archived
                else "No nearby events recorded. Showing measurements at the peak."
                if not case.events
                else "Up to 100 nearby events from flagged intervals. Export omits file and process names.",
                12,
                MUTED,
                400,
                True,
            )
        )
        self.learn = W.QCheckBox("Use this peak sample for learning")
        self.learn.setChecked(case.approved)
        self.learn.setEnabled(case.feedback == "Expected")
        self.learn.toggled.connect(self.set_approval)
        if not case.synthetic:
            box.addWidget(self.learn)
            box.addWidget(
                label(
                    "Choose Expected to enable learning. Tick only for verified activity. Uncheck to revoke.",
                    12,
                    MUTED,
                    400,
                    True,
                )
            )
        foot = line(box)
        foot.addWidget(label("Your review", 13, INK, 600))
        self.choice = Choice()
        self.choice.addItems(LABELS)
        self.choice.setCurrentText(case.feedback)
        self.choice.currentTextChanged.connect(self.update_review)
        foot.addWidget(self.choice)
        foot.addStretch()
        foot.addWidget(button("Export summary", self.export))
        foot.addWidget(button("Done" if case.synthetic else "Save review", self.accept, "Primary"))

    def update_review(self, text):
        self.case.feedback = text
        allowed = text == "Expected" and not self.case.synthetic
        self.learn.setEnabled(allowed)
        if not allowed:
            self.learn.setChecked(False)

    def set_approval(self, checked):
        self.case.approved = (
            checked and self.case.feedback == "Expected" and not self.case.synthetic
        )

    def export(self):
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Export summary", "TraceLens_Activity.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            with open(
                path if path.lower().endswith(".json") else path + ".json", "x", encoding="utf-8"
            ) as f:
                json.dump(self.case.evidence(), f, indent=2)
        except OSError:
            W.QMessageBox.warning(
                self, "Export failed", "Choose a new filename in a writable folder."
            )
