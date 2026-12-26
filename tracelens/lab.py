"""Interactive release review. No telemetry, user files or downloads required."""

import json
from pathlib import Path

import numpy as np
from PySide6 import QtCore as C
from PySide6 import QtGui as G
from PySide6 import QtWidgets as W

from .release import Experiment, report_html
from .ui import (
    BLUE,
    INK,
    MUTED,
    ORANGE,
    RED,
    TEAL,
    Choice,
    Qt,
    button,
    card,
    icon,
    label,
    layout,
    line,
    tone,
)


class Digit(W.QWidget):
    """The original 8x8 input, enlarged with one square per pixel."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(142, 142)
        self.image = None

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        p.setBrush(G.QColor("#0e2c41"))
        p.drawRoundedRect(self.rect(), 11, 11)
        if self.image is not None:
            for y, row in enumerate(self.image):
                for x, pixel in enumerate(row):
                    value = pixel / 16
                    color = G.QColor.fromRgbF(
                        0.09 + 0.54 * value, 0.22 + 0.74 * value, 0.30 + 0.55 * value
                    )
                    p.setBrush(color)
                    p.drawRoundedRect(11 + x * 15, 11 + y * 15, 14, 14, 2, 2)
        p.end()


class Matrix(W.QWidget):
    selected = C.Signal(int, int)

    def __init__(self, data):
        super().__init__()
        self.data = data
        self.active = None
        self.setMinimumSize(320, 256)
        self.setMouseTracking(True)
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding)

    def bounds(self):
        side = min((self.width() - 38) // 10, (self.height() - 24) // 10, 39)
        return (self.width() - 10 * side) // 2 + 8, (self.height() - 10 * side) // 2 + 11, side

    def locate(self, position):
        x, y, step = self.bounds()
        row, col = int((position.y() - y) // step), int((position.x() - x) // step)
        return (row, col) if 0 <= row < 10 and 0 <= col < 10 and self.data[row][col] else None

    def mouseMoveEvent(self, event):
        pair = self.locate(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if pair else Qt.CursorShape.ArrowCursor)
        if pair:
            r, c = pair
            W.QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{self.data[r][c]} images · True digit {r} · Predicted {c}",
                self,
            )
        else:
            W.QToolTip.hideText()

    def mousePressEvent(self, event):
        pair = self.locate(event.position())
        if pair and event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(*pair)

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        x, y, s = self.bounds()
        align = Qt.AlignmentFlag.AlignCenter
        f = p.font()
        f.setPixelSize(12 if s > 25 else 11)
        f.setWeight(G.QFont.Weight.DemiBold)
        p.setFont(f)
        for r in range(10):
            p.setPen(G.QColor(MUTED))
            p.drawText(C.QRect(x - 24, y + r * s, 21, s - 2), align, str(r))
            p.drawText(C.QRect(x + r * s, y - 22, s - 2, 19), align, str(r))
            for c in range(10):
                n = self.data[r][c]
                rect = C.QRectF(x + c * s + 1, y + r * s + 1, s - 3, s - 3)
                if self.active == (r, c):
                    p.setPen(G.QPen(G.QColor("#0e293c"), 2.3))
                else:
                    p.setPen(Qt.PenStyle.NoPen)
                fill = (
                    ("#007767" if n >= 37 else "#3a9285")
                    if r == c
                    else (
                        "#f0f4f6"
                        if not n
                        else "#ffdfcb"
                        if n < 3
                        else "#f59a62"
                        if n < 6
                        else "#b74329"
                    )
                )
                p.setBrush(G.QColor(fill))
                p.drawRoundedRect(rect, 4, 4)
                if n:
                    p.setPen(G.QColor("white" if n >= 6 or r == c else "#743614"))
                    p.drawText(rect, align, str(n))
        p.end()


def action(text, fn):
    w = button(text, fn)
    w.setStyleSheet(
        "QPushButton{background:#00796b;color:white;border:0;padding:10px 17px;border-radius:7px;}"
        "QPushButton:hover{background:#005e52;}"
    )
    return w


class ReleaseLab(W.QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = Experiment()
        self.setWindowTitle("TraceLens  •  Model release lab")
        self.setWindowIcon(icon())
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumSize(820, 550)
        size = W.QApplication.primaryScreen().availableGeometry()
        self.resize(min(size.width() - 30, 1190), min(size.height() - 52, 820))
        root = W.QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        main = layout(root)
        top = W.QFrame()
        top.setObjectName("Header")
        header = layout(top, False, gap=10)
        header.setContentsMargins(24, 12, 24, 12)
        mark = W.QLabel()
        mark.setPixmap(icon().pixmap(31, 31))
        header.addWidget(mark)
        header.addWidget(label("TraceLens", 20, "white", 700))
        header.addWidget(label("   /   Model release lab", 14, "#bce3e7", 500))
        header.addStretch()
        header.addWidget(label("ISOLATED DEMO", 11, "#92ebd4", 700))
        header.addSpacing(8)
        header.addWidget(button("Export report", self.export, "Primary"))
        main.addWidget(top)
        viewport = W.QScrollArea()
        viewport.setWidgetResizable(True)
        body = W.QWidget()
        body.setObjectName("Root")
        body.setMinimumSize(960, 702)
        viewport.setWidget(body)
        main.addWidget(viewport, 1)
        box = layout(body, margin=21, gap=13)
        hero, b = card(15, 7)
        box.addWidget(hero)
        row = line(b, 13)
        self.state = label("")
        self.headline = label("", 19, INK, 700)
        row.addWidget(self.state)
        row.addWidget(self.headline)
        row.addStretch()
        row.addWidget(button("View evidence", self.evidence))
        self.stage_button = action("Stage candidate", self.stage)
        row.addWidget(self.stage_button)
        self.blurb = label("", 13, MUTED, 400, True)
        b.addWidget(self.blurb)
        metrics = line(box, 12)
        a, z = self.data.metrics
        fdelta = 100 * (z["macro_f1"] - a["macro_f1"])
        values = [
            (
                "REFERENCE ACCURACY",
                f"{a['accuracy']:.2%}",
                f"{len(self.data.training):,} training images",
                TEAL,
            ),
            (
                "CANDIDATE ACCURACY",
                f"{z['accuracy']:.2%}",
                f"{len(self.data.small):,} training images",
                INK,
            ),
            (
                "MACRO F1 CHANGE",
                f"{fdelta:+.2f} pp",
                "Limit of 2.00 points lost",
                RED if fdelta < -2 else TEAL,
            ),
            (
                "CHANGED PREDICTIONS",
                f"{len(self.data.changed)} / {len(self.data.test)}",
                f"{len(self.data.regressions)} new errors   ·   {len(self.data.fixes)} fixes",
                INK,
            ),
        ]
        for title, num, desc, color in values:
            area, col = card(14, 3)
            col.addWidget(label(title, 11, MUTED, 650))
            col.addWidget(label(num, 24, color, 700))
            col.addWidget(label(desc, 12, MUTED))
            metrics.addWidget(area, 1)
        panels = line(box, 13)
        box.setStretchFactor(panels, 1)
        left, b = card(16, 6)
        panels.addWidget(left, 10)
        b.addWidget(label("Candidate confusion matrix", 17, INK, 650))
        b.addWidget(label("Rows show true digits. Columns show predictions.", 12, MUTED))
        self.matrix = Matrix(z["confusion"])
        self.matrix.selected.connect(self.select_cell)
        b.addWidget(self.matrix, 1)
        bar = line(b, 10)
        bar.addWidget(label("●  Correct", 12, TEAL, 600))
        bar.addWidget(label("●  Errors", 12, ORANGE, 600))
        bar.addStretch()
        bar.addWidget(label("Select a count to inspect it.", 12, MUTED))
        right, b = card(17, 10)
        panels.addWidget(right, 12)
        row = line(b)
        row.addWidget(label("Inspect a prediction", 17, INK, 650))
        row.addStretch()
        self.group = Choice()
        self.group.addItems(["New errors", "Fixes", "All changes", "All samples"])
        self.group.currentIndexChanged.connect(self.choose_group)
        row.addWidget(self.group)
        self.context = label("", 12, MUTED)
        b.addWidget(self.context)
        content = line(b, 20)
        self.digit = Digit()
        content.addWidget(self.digit)
        spec = W.QVBoxLayout()
        spec.setSpacing(6)
        content.addLayout(spec, 1)
        self.actual = label("", 19, INK, 700)
        spec.addWidget(self.actual)
        self.model_values = []
        for title in ["Reference", "Candidate"]:
            row = line(spec, 6)
            row.addWidget(label(title, 13, MUTED, 600))
            row.addStretch()
            self.model_values.append(label("", 14, INK, 700))
            row.addWidget(self.model_values[-1])
        spec.addWidget(label("Percentages are model scores.", 11, MUTED))
        self.explanation = label("", 13, INK, 500, True)
        self.explanation.setMinimumHeight(52)
        b.addWidget(self.explanation)
        self.recall_label = label("", 12, MUTED, 600)
        b.addWidget(self.recall_label)
        self.rates = []
        for title, color in [("Reference", TEAL), ("Candidate", BLUE)]:
            row = line(b, 8)
            legend = label(title, 12, MUTED)
            legend.setFixedWidth(83)
            row.addWidget(legend)
            bar = W.QProgressBar()
            bar.setTextVisible(False)
            bar.setRange(0, 1000)
            bar.setStyleSheet("QProgressBar::chunk{background:" + color + ";border-radius:4px;}")
            value = label("", 12, color, 650)
            value.setFixedWidth(61)
            row.addWidget(bar, 1)
            row.addWidget(value)
            self.rates.append((bar, value))
        b.addStretch()
        row = line(b)
        self.prev = button("‹   Previous", lambda: self.move(-1))
        self.next = button("Next   ›", lambda: self.move(1))
        row.addWidget(self.prev)
        row.addStretch()
        self.position = label("", 12, MUTED, 600)
        row.addWidget(self.position)
        row.addStretch()
        row.addWidget(self.next)
        footer = line(box)
        footer.addWidget(
            label(
                "UCI Digits    /    8 × 8 pixels    /    Same 450 test images for both models",
                12,
                MUTED,
            )
        )
        footer.addStretch()
        footer.addWidget(label("No live monitoring in this window", 12, MUTED))
        self.choose_group(0)
        self.refresh_state()

    def choose_group(self, index):
        if index < 0:
            return
        run = self.data
        groups = [run.regressions, run.fixes, run.changed, np.arange(len(run.test))]
        self.indices = groups[index]
        self.matrix.active = None
        self.matrix.update()
        self.description = self.group.itemText(index)
        self.pos = 0
        self.draw_case()

    def select_cell(self, r, c):
        self.group.setCurrentIndex(-1)
        self.group.setPlaceholderText("Matrix cell")
        self.indices = np.flatnonzero((self.data.truth == r) & (self.data.pred[1] == c))
        self.indices = self.indices[np.argsort(self.data.pred[0][self.indices] != r, kind="stable")]
        self.matrix.active = (r, c)
        self.matrix.update()
        self.description = f"True {r}  →  predicted {c}"
        self.pos = 0
        self.draw_case()

    def move(self, direction):
        if len(self.indices):
            self.pos = (self.pos + direction) % len(self.indices)
            self.draw_case()

    def draw_case(self):
        run = self.data
        n = len(self.indices)
        for btn in (self.prev, self.next):
            btn.setEnabled(n > 1)
        if not n:
            self.context.setText("No examples in this group.")
            self.recall_label.setText("")
            for bar, value in self.rates:
                bar.setValue(0)
                value.clear()
            self.digit.image = None
            self.digit.update()
            for w in [self.actual, self.position, self.explanation, *self.model_values]:
                w.setText("")
            return
        idx = self.indices[self.pos]
        self.position.setText(f"{self.pos + 1} of {n}")
        true = int(run.truth[idx])
        self.actual.setText(f"True digit   {true}")
        self.context.setText(f"{self.description}    /    Dataset row {run.test[idx]}")
        self.digit.image = run.images[idx]
        self.digit.update()
        for j, out in enumerate(self.model_values):
            pred = run.pred[j][idx]
            prob = run.probs[j][idx, pred]
            color = TEAL if pred == true else RED
            out.setText(f"{pred}    ·    {prob:.1%}")
            out.setStyleSheet(f"font-size:14px;font-weight:700;color:{color}")
        self.recall_label.setText(f"Recall for digit {true}")
        for m, (bar, value) in zip(run.metrics, self.rates):
            rate = m["recall_by_digit"][true]
            bar.setValue(round(1000 * rate))
            value.setText(f"{rate:.1%}")
        pred = run.pred[1][idx]
        count = run.metrics[1]["confusion"][true][pred]
        total = sum(run.metrics[1]["confusion"][true])
        self.explanation.setText(
            f"Of {total} test images labeled {true}, the candidate predicted {pred} on {count}. "
            f"The reference got {run.metrics[0]['confusion'][true][true]} of these {total} correct."
        )

    def refresh_state(self):
        self.data.refresh()
        current = self.data.review
        self.state.setText(current)
        ok = current in ("REFERENCE", "PASS")
        tone(self.state, TEAL if ok else RED, "#dcf5ed" if ok else "#ffe1dd")
        self.stage_button.setText("Restore demo" if self.data.staged else "Stage candidate")
        if current == "REFERENCE":
            self.headline.setText("Would you release this model?")
            self.blurb.setText(
                "Compare both trained models below. Stage the candidate to replace a temporary JSON file and run both release checks."
            )
        elif current == "HOLD":
            self.headline.setText("Candidate held for review")
            issues = []
            if not self.data.checks["bytes_match_reference"]:
                issues.append("The SHA-256 fingerprint changed.")
            if not self.data.checks["macro_f1_within_tolerance"]:
                issues.append("Macro F1 fell beyond the demo limit.")
            self.blurb.setText(
                " ".join(issues) + " A change alone cannot establish malicious intent."
            )
        elif current == "PASS":
            self.headline.setText("Both checks passed")
            self.blurb.setText(
                "The measured bytes match the reference and the score is within tolerance."
            )
        else:
            self.headline.setText("Unable to verify the measured file")
            self.blurb.setText(
                "The metrics apply only to the two generated models. Reopen the lab for a clean demonstration."
            )

    def stage(self):
        try:
            self.data.stage(not self.data.staged)
            self.refresh_state()
        except OSError as exc:
            W.QMessageBox.warning(self, "Staging failed", str(exc))

    def evidence(self):
        self.refresh_state()
        d = self.data.report()
        x = d["integrity"]
        msg = W.QMessageBox(self)
        msg.setWindowTitle("Release evidence")
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        msg.setText(
            f"File check   /   {x['status']}\n\nReference SHA-256\n{x['expected']}\n\n"
            f"Observed SHA-256\n{x['observed']}\n\n"
            f"Reference macro F1   {d['reference']['macro_f1']:.4f}\n"
            f"Candidate macro F1   {d['candidate']['macro_f1']:.4f}\n\n"
            "Macro F1 gives every digit equal weight. The limit is a two-point drop.\n"
            "The models differ in training-set size. No user model was loaded."
        )
        msg.exec()

    def export(self):
        self.refresh_state()
        name, fmt = W.QFileDialog.getSaveFileName(
            self,
            "Export release report",
            "TraceLens_Release.html",
            "HTML report (*.html);;JSON evidence (*.json)",
        )
        if not name:
            return
        ext = ".json" if "JSON" in fmt else ".html"
        path = Path(name)
        if path.suffix.lower() not in (".html", ".json"):
            path = Path(str(path) + ext)
            if path.exists():
                W.QMessageBox.warning(self, "Name in use", "Choose a different report filename.")
                return
        try:
            data = self.data.report()
            text = (
                json.dumps(data, indent=2) if path.suffix.lower() == ".json" else report_html(data)
            )
            with path.open("x", encoding="utf-8") as out:
                out.write(text)
        except FileExistsError:
            W.QMessageBox.warning(self, "Name in use", "Choose a new report filename.")
        except OSError as exc:
            W.QMessageBox.warning(self, "Export failed", str(exc))

    def closeEvent(self, event):
        self.data.close()
        event.accept()
