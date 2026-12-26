"""Installer review panel and isolated, non-executable interview demonstration."""

import json
import os
import time
from datetime import datetime
from pathlib import Path

from . import installer as engine
from .ui import (
    INK,
    MUTED,
    ORANGE,
    RED,
    TEAL,
    C,
    Qt,
    W,
    button,
    card,
    icon,
    label,
    layout,
    line,
    table,
    tone,
)


def short(text, limit=210):
    return "".join(c if c.isprintable() else "?" for c in str(text))[:limit]


def evidence(item):
    digest = item.get("digest")
    result = item.get("amsi")
    info = item.get("info", {})
    state = item.get("state")
    if item.get("demo"):
        return [
            ("01", "Read sample", f"{item.get('size', 0)} bytes of ordinary text"),
            ("02", "Calculate SHA-256", digest[:24] + "…" if digest else "Unavailable"),
            (
                "03",
                "Check local policy",
                "Exact deny-rule match" if state == "BLOCKED" else "Sample unavailable",
            ),
            ("04", "Stop launch", "No executable ran. This is a local rule."),
        ]
    status = (
        "Active and current" if engine.is_active(info) else "Unconfirmed" if info else "No result"
    )
    verdict = {0: "Clean response", 1: "No detection reported"}.get(result)
    if type(result) is int and not verdict:
        verdict = (
            "Threat detected"
            if result >= 32768
            else "Denied by policy"
            if 16384 <= result <= 20479
            else "Unresolved risk"
        )
    rows = [
        ("01", "File identity", f"{item['size']:,} bytes checked" if digest else "Unavailable"),
        ("02", "Windows AMSI", verdict or "No result"),
        ("03", "Microsoft Defender", status),
        ("04", "Publisher signature", short(info.get("Signature") or "No result")),
        (
            "05",
            "Launch",
            {"REVIEW": "Awaiting your confirmation", "REQUESTED": "Handed to Windows"}.get(
                state, "Kept closed"
            ),
        ),
    ]
    return rows


class Job(C.QThread):
    def __init__(self, path, action):
        super().__init__()
        self.path, self.action = path, action
        self.result = None

    def run(self):
        self.result = engine.scan_process(self.path)


class Protection(W.QScrollArea):
    event = C.Signal(str, str)
    idle = C.Signal()

    def __init__(self, interview=False, parent=None):
        super().__init__(parent)
        self.interview = interview
        self.worker = None
        self.closing = False
        self.path = self.item = None
        self.pending = {}
        self.history = []
        self.setWidgetResizable(True)
        page = W.QWidget()
        page.setMinimumSize(960, 623)
        page.setObjectName("Root")
        self.setWidget(page)
        box = layout(page, margin=21, gap=12)
        heading = line(box)
        heading.addWidget(label("Installer protection", 22, INK, 700))
        heading.addStretch()
        self.run_demo = button("Run safe demo", self.training)
        heading.addWidget(self.run_demo)
        self.choose = button("Check installer", self.pick, "Primary")
        self.choose.setVisible(not interview)
        heading.addWidget(self.choose)
        if interview:
            from .evaluation import open_demo

            heading.addWidget(button("Investigate ML alert", self.exercise))
            heading.addWidget(button("Alert quality lab", lambda: open_demo(self)))
        self.lab_button = button("Open ML release lab", self.launch_lab, "Primary")
        self.lab_button.setVisible(interview)
        heading.addWidget(self.lab_button)
        self.lab = None
        block, b = card(16, 7)
        box.addWidget(block)
        row = line(b)
        self.badge = label("READY", 12, TEAL, 700)
        tone(self.badge, TEAL, "#e2f6ef")
        row.addWidget(self.badge)
        self.title = label("Choose an installer to review", 18, INK, 700)
        self.title.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        row.addWidget(self.title, 1)
        self.export_btn = button("Export evidence", self.export)
        self.export_btn.setEnabled(False)
        row.addWidget(self.export_btn)
        self.open = button("Review and open", self.confirm)
        self.open.setEnabled(False)
        row.addWidget(self.open)
        self.reason = label(
            "TraceLens checks the selected file before allowing an open request. A scan never starts an installation by itself.",
            13,
            MUTED,
            400,
            True,
        )
        b.addWidget(self.reason)
        center = W.QHBoxLayout()
        center.setSpacing(12)
        box.addLayout(center, 1)
        left, timeline = card(15, 9)
        center.addWidget(left, 6)
        timeline.addWidget(label("Decision timeline", 16, INK, 650))
        self.rows = table(
            ["Step", "Check", "Evidence"], [50, 162, 0], lambda r, c: TEAL if c == 0 else None
        )
        self.rows.setMinimumHeight(185)
        timeline.addWidget(self.rows, 1)
        self.digest = label("SHA-256 will appear after a file is read.", 11, MUTED, 500, True)
        self.digest.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        timeline.addWidget(self.digest)
        right, r = card(15, 9)
        center.addWidget(right, 4)
        r.addWidget(label("Interview mode" if interview else "Windows protection", 16, INK, 650))
        self.health = label(
            "No live device data in this demo."
            if interview
            else "Check Defender status or select a local installer.",
            13,
            TEAL,
            600,
            True,
        )
        r.addWidget(self.health)
        self.explain = label(
            "The training rule compares a harmless file with a known SHA-256. A match prevents opening. Investigate a simulated backup with Isolation Forest, then compare two trained models on 450 images."
            if interview
            else "Only files opened through TraceLens use this gate. Microsoft Defender handles system-wide protection. Check its Protection history for actual detections.",
            13,
            MUTED,
            400,
            True,
        )
        r.addWidget(self.explain)
        self.publisher = label("", 12, INK, 500, True)
        r.addWidget(self.publisher)
        r.addStretch()
        self.auto = W.QCheckBox("Scan new installers in the watched folder")
        self.status_btn = button("Check Defender", self.status)
        self.security = button("Windows Security", self.windows_security, "Link")
        self.auto.toggled.connect(self.reset_pending)
        if not interview:
            r.addWidget(self.auto)
            row = line(r)
            row.addWidget(self.status_btn)
            row.addWidget(self.security)
        footer, f = card(13, 6)
        box.addWidget(footer)
        row = line(f)
        row.addWidget(label("Recent decisions", 14, INK, 650))
        row.addStretch()
        row.addWidget(label("This session only   /   Most recent first", 11, MUTED))
        self.log = table(
            ["Time", "Source", "File", "Decision"],
            [95, 130, 0, 130],
            lambda row, c: (
                (RED if row[3] == "BLOCKED" else ORANGE if row[3] == "HELD" else TEAL)
                if c == 3
                else None
            ),
        )
        self.log.setFixedHeight(108)
        f.addWidget(self.log)
        self.timer = C.QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.drain)
        self.timer.start()
        if interview:
            self.training()

    @property
    def busy(self):
        return self.worker is not None

    def set_busy(self, busy):
        for control in [self.choose, self.status_btn, self.run_demo]:
            control.setEnabled(not busy)
        self.export_btn.setEnabled(not busy and bool(self.item))
        self.open.setEnabled(False)

    def exercise(self):
        from .investigation import Investigation, exercise

        dialog = Investigation(exercise(), self)
        dialog.exec()
        dialog.deleteLater()

    def launch_lab(self):
        from .lab import ReleaseLab

        if self.lab is None:
            self.lab = ReleaseLab(self)
            self.lab.destroyed.connect(self.forget_lab)
        self.lab.show()
        self.lab.raise_()
        self.lab.activateWindow()

    def forget_lab(self, *_):
        self.lab = None

    def windows_security(self):
        try:
            os.startfile("windowsdefender:")
        except (AttributeError, OSError):
            self.health.setText("Open Windows Security from the Windows Start menu.")

    def reset_pending(self, *_):
        self.pending.clear()

    def enqueue(self, folder, names):
        if self.closing or self.interview or not self.auto.isChecked():
            return
        for name in names:
            if len(self.pending) >= 10:
                self.event.emit("Skipped", "Queue full. Check remaining files manually.")
                return
            p = folder / name
            if p.parent == folder and p.suffix.lower() in {".msi", ".exe"}:
                self.pending[p] = time.monotonic() + 2

    def drain(self):
        if self.busy and not self.closing:
            elapsed = int(time.monotonic() - self.scan_started)
            self.health.setText(f"Windows checks in progress   /   {elapsed} s")
            return
        if self.busy or self.closing or not self.auto.isChecked() or not self.pending:
            return
        for p, due in list(self.pending.items()):
            if due <= time.monotonic():
                del self.pending[p]
                self.start(p, "Folder")
                break

    def training(self):
        if self.busy or self.closing:
            return
        try:
            result = engine.demo()
        except OSError:
            result = engine.report("HELD", "Training marker unavailable.", demo=True)
        self.show_result(engine.DEMO_FILE, result, "Safe demo")

    def status(self):
        self.start(None, "Status")

    def pick(self):
        if self.interview or self.busy:
            return
        name, _ = W.QFileDialog.getOpenFileName(
            self, "Choose one local installer", "", "Windows installers (*.exe *.msi)"
        )
        if name and not self.busy:
            self.start(Path(name), "Manual")

    def start(self, path, action):
        if self.busy or self.closing or self.interview:
            return
        self.set_busy(True)
        self.scan_started = time.monotonic()
        self.health.setText("Checking Windows protection…")
        if action != "Status":
            self.badge.setText("CHECKING")
            tone(self.badge, TEAL, "#e2f6ef")
            self.title.setText(short(path.name))
            self.reason.setText("Waiting for the Windows checks. The file remains closed.")
            self.rows.model().put([])
            self.digest.clear()
            self.publisher.clear()
        self.worker = Job(path, action)
        self.worker.finished.connect(self.finish)
        self.worker.start()

    @C.Slot()
    def finish(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if self.closing:
            self.idle.emit()
            return
        item = job.result or engine.report("HELD", "No decision returned.")
        info = item.get("info", {})
        if info:
            state = "Active" if engine.is_active(info) else "Check Windows Security"
            self.health.setText(f"{state}    /    {datetime.now():%H:%M:%S}")
        else:
            self.health.setText("Defender status unconfirmed.")
        if job.action == "Status":
            if not info:
                self.health.setText(short(item["reason"]))
            self.set_busy(False)
            self.open.setEnabled(
                bool(
                    self.item
                    and engine.may_review(self.item)
                    and engine.is_active(info)
                    and self.origin == "Manual"
                )
            )
            return
        if job.action == "Recheck" and engine.may_review(item):
            try:
                engine.verified_open(job.path, self.item, item)
            except engine.Refused as exc:
                item.update(state="HELD", reason=str(exc))
            except Exception:
                item.update(
                    state="HELD",
                    reason="Windows did not complete the open request. Review Protection history.",
                )
            else:
                item.update(
                    state="REQUESTED",
                    reason="Open request handed to Windows. Installation and completion are unconfirmed.",
                )
        self.show_result(job.path, item, job.action)

    def show_result(self, path, item, source):
        self.item, self.path, self.origin = item, path, source
        self.set_busy(False)
        state = item["state"]
        self.badge.setText(state)
        tone(
            self.badge,
            *(
                {"BLOCKED": (RED, "#ffe1dd"), "HELD": (ORANGE, "#fff0db")}.get(
                    state, (TEAL, "#e2f6ef")
                )
            ),
        )
        name = short(path.name)
        self.title.setText("Safe demo   /   " + name if item.get("demo") else name)
        self.reason.setText(
            item["reason"]
            + (
                " Select manually to review opening."
                if source == "Folder" and state == "REVIEW"
                else ""
            )
        )
        self.digest.setText("SHA-256    " + str(item.get("digest", "Unavailable")))
        self.publisher.setText(short(item.get("info", {}).get("Publisher") or "", 130))
        self.rows.model().put(evidence(item))
        self.open.setEnabled(
            bool(source == "Manual" and not self.interview and engine.may_review(item))
        )
        self.history.insert(0, (datetime.now().strftime("%H:%M:%S"), source, name, state))
        self.history = self.history[:100]
        self.log.model().put(self.history)
        if not item.get("demo"):
            self.event.emit(state, name)

    def confirm(self):
        if (
            self.interview
            or self.busy
            or not self.item
            or self.origin != "Manual"
            or not engine.may_review(self.item)
        ):
            return
        selected = self.item
        msg = W.QMessageBox(self)
        msg.setWindowTitle("Confirm the publisher and file")
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.setText(
            f"{short(self.path, 450)}\n\nPublisher\n{short(selected['info']['Publisher'], 400)}\n\n"
            "Only proceed if you trust the source. A signature and a scan cannot guarantee safety. "
            "Repeat all checks and ask Windows to open this installer?"
        )
        msg.setStandardButtons(W.QMessageBox.StandardButton.Yes | W.QMessageBox.StandardButton.No)
        msg.setDefaultButton(W.QMessageBox.StandardButton.No)
        if (
            msg.exec() == W.QMessageBox.StandardButton.Yes
            and self.item is selected
            and not self.busy
        ):
            self.start(self.path, "Recheck")

    def export(self):
        if self.busy or not self.item:
            return
        item = self.item.copy()
        source = self.origin
        target, _ = W.QFileDialog.getSaveFileName(
            self, "Export decision", "TraceLens_Decision.json", "JSON evidence (*.json)"
        )
        if not target:
            return
        if not target.lower().endswith(".json"):
            target += ".json"
        try:
            with open(target, "x", encoding="utf8") as out:
                json.dump(
                    dict(
                        schema="tracelens-installer-v1",
                        source=source,
                        decision=item,
                        evidence=evidence(item),
                    ),
                    out,
                    indent=2,
                )
        except OSError:
            W.QMessageBox.warning(self, "Export failed", "Use a new filename in a writable folder.")

    def stop(self):
        self.closing = True
        self.timer.stop()
        self.reset_pending()
        if self.lab:
            self.lab.close()


class Interview(W.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TraceLens   /   Interview demo")
        self.setWindowIcon(icon())
        self.resize(1110, 745)
        page = W.QWidget()
        page.setObjectName("Root")
        box = layout(page)
        head = W.QFrame()
        head.setObjectName("Header")
        header = layout(head, False, margin=17)
        header.addWidget(label("TraceLens    /    Security review", 18, "white", 700))
        header.addStretch()
        header.addWidget(label("ISOLATED DEMO    •    NO LIVE FILES", 12, "#93ead5", 650))
        box.addWidget(head)
        self.panel = Protection(True, self)
        box.addWidget(self.panel, 1)
        self.setCentralWidget(page)

    def closeEvent(self, event):
        self.panel.stop()
        event.accept()
