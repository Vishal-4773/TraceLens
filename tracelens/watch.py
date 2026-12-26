"""Opt-in byte-level verification for local ML artifacts. Never deserialize them."""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from PySide6 import QtCore as C
from PySide6 import QtWidgets as W

from .guard import check, digest_ref
from .ui import INK, MUTED, RED, TEAL, Qt, button, card, label, layout, line, table

MAX_REGISTERED = 12


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def short(name):
    return "".join(c if c.isprintable() else "?" for c in str(name))[:140]


class Registry:
    def __init__(self, root):
        root.mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(root / "model_files.sqlite3", timeout=3)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS models(
                id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, expected TEXT NOT NULL,
                added TEXT NOT NULL, checked TEXT, report TEXT)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS transitions(
                id INTEGER PRIMARY KEY, ref INTEGER NOT NULL, stamp TEXT NOT NULL,
                status TEXT NOT NULL, digest TEXT)""")

    def register(self, path, expected):
        name = os.path.normcase(os.path.abspath(path))
        if len(self.items()) >= MAX_REGISTERED:
            raise ValueError(
                f"Limit of {MAX_REGISTERED} watched files. Stop watching a file to make room."
            )
        if not Path(name).is_file():
            raise ValueError("Choose a regular file on this computer.")
        with self.db:
            self.db.execute(
                "INSERT INTO models(path,expected,added) VALUES (?,?,?)",
                (name, digest_ref(expected), utc_now()),
            )

    def items(self):
        items = []
        for i, path, expected, added, checked, payload in self.db.execute(
            "SELECT id,path,expected,added,checked,report FROM models ORDER BY id DESC"
        ):
            try:
                report = json.loads(payload) if payload is not None else {}
                if checked:
                    datetime.fromisoformat(checked).astimezone()
                if not isinstance(report, dict):
                    raise ValueError
                if payload is not None:
                    status = report.get("status")
                    if status not in ("Match", "Changed", "Missing", "Unavailable"):
                        raise ValueError
                    observed = report.get("observed")
                    if status in ("Match", "Changed"):
                        if (digest_ref(observed) == digest_ref(expected)) != (status == "Match"):
                            raise ValueError
                    elif observed is not None:
                        raise ValueError
            except (TypeError, ValueError, AttributeError, OverflowError, OSError, RecursionError):
                checked = None
                report = dict(status="Unavailable", reason="Saved check unreadable. Run Check now.")
            items.append(
                dict(
                    id=i, path=path, expected=expected, added=added, checked=checked, report=report
                )
            )
        return items

    def update(self, item, report):
        old = item["report"]
        changed = any(old.get(k) != report.get(k) for k in ("observed", "status", "reason"))
        stamp = utc_now()
        with self.db:
            self.db.execute(
                "UPDATE models SET checked=?,report=? WHERE id=?",
                (stamp, json.dumps(report), item["id"]),
            )
            if changed:
                self.db.execute(
                    "INSERT INTO transitions(ref,stamp,status,digest) VALUES(?,?,?,?)",
                    (item["id"], stamp, report["status"], report["observed"]),
                )
                self.db.execute(
                    """DELETE FROM transitions WHERE id IN (SELECT id FROM transitions
                    WHERE ref=? ORDER BY id DESC LIMIT -1 OFFSET 100)""",
                    (item["id"],),
                )
        return changed

    def evidence(self, item):
        results = self.db.execute(
            "SELECT stamp,status,digest FROM transitions WHERE ref=? ORDER BY id DESC",
            (item["id"],),
        ).fetchall()
        return {
            "schema": "tracelens-integrity-v1",
            "reference_added_utc": item["added"],
            "last_checked_utc": item["checked"],
            "last_check": item["report"],
            "expected": item["expected"],
            "changes_latest_first": [
                dict(timestamp_utc=t, status=s, observed=d) for t, s, d in results
            ],
        }

    def remove(self, key):
        with self.db:
            self.db.execute("DELETE FROM transitions WHERE ref=?", (key,))
            self.db.execute("DELETE FROM models WHERE id=?", (key,))


class Scan(C.QThread):
    """Read at most one chunk at a time and check for interruption."""

    result = C.Signal(object, object)

    def __init__(self, items):
        super().__init__()
        self.items = items

    def run(self):
        for item in self.items:
            if self.isInterruptionRequested():
                return
            try:
                report = check(item["path"], item["expected"], self.isInterruptionRequested)
            except InterruptedError:
                return
            except ValueError:
                report = {"status": "Unavailable", "observed": None, "reason": "Invalid reference"}
            self.result.emit(item, report)


class WatchPanel(W.QScrollArea):
    changed = C.Signal(str, str)
    shutdown_complete = C.Signal()

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.active = False
        self.busy = False
        self.worker = None
        self.lab = None
        self.has_issue = False
        self.closing = False
        self.registry = Registry(root)
        self.timer = C.QTimer(self)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self.scan)
        page = W.QWidget()
        page.setMinimumSize(945, 580)
        page.setObjectName("Root")
        self.setWidget(page)
        box = layout(page, margin=22, gap=13)
        top = line(box)
        top.addWidget(label("Model integrity", 23, INK, 700))
        top.addStretch()
        self.open_lab = button("Open release lab", self.launch)
        top.addWidget(self.open_lab)
        self.scan_btn = button("Check now", self.scan)
        top.addWidget(self.scan_btn)
        self.add_btn = button("Watch a model", self.add, "Primary")
        top.addWidget(self.add_btn)
        area, b = card()
        box.addWidget(area, 1)
        self.status = label("No model files registered", 14, INK, 650)
        b.addWidget(self.status)
        b.addWidget(
            label(
                "Choose a local model and supply its trusted SHA-256 digest. TraceLens reads the bytes without loading the model.",
                13,
                MUTED,
                400,
                True,
            )
        )
        self.view = table(
            ["File", "Last result", "Last checked", "Observed SHA-256"],
            [0, 134, 175, 215],
            lambda row, col: (
                (TEAL if row[1] == "Match" else RED if row[1] != "Pending" else MUTED)
                if col == 1
                else None
            ),
        )
        self.view.selectionModel().selectionChanged.connect(self.show_selected)
        b.addWidget(self.view, 1)
        b.addWidget(
            label(
                "Checks run every 30 seconds while monitoring. The watch list applies across folders. Limit of 12 files, 512 MiB each.",
                12,
                MUTED,
                400,
                True,
            )
        )
        area, b = card()
        box.addWidget(area)
        tools = line(b)
        tools.addWidget(label("Verification record", 16, INK, 650))
        tools.addStretch()
        self.export_btn = button("Export evidence", self.export)
        self.forget_btn = button("Stop watching", self.forget)
        tools.addWidget(self.export_btn)
        tools.addWidget(self.forget_btn)
        self.detail = label("", 13, INK, 400, True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.digests = label("", 12, MUTED, 400, True)
        self.digests.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b.addWidget(self.detail)
        b.addWidget(self.digests)
        self.warning = label("", 12, RED, 500, True)
        b.addWidget(self.warning)
        self.refresh()

    def launch(self):
        from .lab import ReleaseLab

        if not self.lab:
            self.lab = ReleaseLab(self)
            self.lab.destroyed.connect(self.forget_lab)
        self.lab.showNormal()
        self.lab.raise_()
        self.lab.activateWindow()

    def forget_lab(self, *_):
        self.lab = None

    def add(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "Select a local model artifact")
        if not path:
            return
        if path.startswith(("//", "\\\\")):
            W.QMessageBox.warning(
                self, "Choose a local file", "Network shares are outside this monitor's scope."
            )
            return
        expected, ok = W.QInputDialog.getText(
            self,
            "Register approved model",
            "Paste the 64-character SHA-256 digest from a trusted release record.\n"
            "TraceLens stores this file path and digest locally for future checks.",
        )
        if not ok:
            return
        try:
            self.registry.register(path, expected)
        except sqlite3.IntegrityError:
            W.QMessageBox.information(
                self,
                "Already registered",
                "This file already has a reference. Check the current result first.",
            )
            return
        except (ValueError, OSError, sqlite3.Error) as exc:
            W.QMessageBox.warning(self, "Could not register", str(exc))
            return
        self.refresh()
        self.view.selectRow(0)
        self.scan()

    def selected(self):
        indices = self.view.selectionModel().selectedRows()
        if indices and indices[0].row() < len(self.items):
            return self.items[indices[0].row()]
        return None

    def show_selected(self, *_):
        item = self.selected()
        self.export_btn.setEnabled(bool(item and item["report"]))
        self.forget_btn.setEnabled(bool(item) and not self.busy)
        if not item:
            self.detail.setText(
                "Select a model to compare its fingerprint with the approved reference."
            )
            self.digests.setText(
                "Use the release lab to try a controlled model change in an isolated temporary folder."
            )
            return
        info = item["report"]
        outcome = info.get("status", "Pending")
        note = {
            "Match": "Bytes match. Verify the origin of your reference separately.",
            "Changed": "Review this model version with its owner before using it.",
            "Missing": "The registered path is missing. Check for a move or a deletion.",
            "Pending": "Waiting for the next file check.",
            "Unavailable": info.get("reason", "Could not read this file."),
        }
        self.detail.setText(
            f"{outcome}   /   {short(item['path'])}\n{note.get(outcome, 'Check the saved record.')}"
        )
        self.digests.setText(
            "Expected    "
            + item["expected"]
            + "\nObserved    "
            + str(info.get("observed") or "No digest available")
        )

    def refresh(self):
        old = self.selected() if hasattr(self, "items") else None
        self.items = self.registry.items()
        rows = []
        for item in self.items:
            data = item["report"]
            state = data.get("status", "Pending")
            when = (
                datetime.fromisoformat(item["checked"]).astimezone().strftime("%d %b  %H:%M:%S")
                if item["checked"]
                else "—"
            )
            part = (data["observed"][:18] + "…") if data.get("observed") else "—"
            rows.append([short(Path(item["path"]).name), state, when, part])
        self.view.model().put(rows)
        if self.items:
            self.view.selectRow(
                next((i for i, item in enumerate(self.items) if old and item["id"] == old["id"]), 0)
            )
        issues = sum(r[1] not in ("Match", "Pending") for r in rows)
        self.has_issue = bool(issues)
        state = (
            "Checking files…"
            if self.busy
            else "Auto-check on"
            if self.active
            else "Auto-check paused"
        )
        self.status.setText(f"{state}    /    {len(rows)} registered    /    {issues} need review")
        self.scan_btn.setEnabled(bool(rows) and not self.busy)
        self.add_btn.setEnabled(not self.busy)
        self.show_selected()

    def scan(self):
        if self.closing or self.busy or not self.items:
            return
        self.busy = True
        self.refresh()
        self.worker = Scan(list(self.items))
        self.worker.result.connect(self.record)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    @C.Slot(object, object)
    def record(self, item, report):
        if self.closing:
            return
        try:
            transition = self.registry.update(item, report)
            self.refresh()
            if transition:
                self.changed.emit(report["status"], short(Path(item["path"]).name))
        except sqlite3.Error as exc:
            self.warning.setText(f"Could not save a check. {exc}")

    @C.Slot()
    def complete(self):
        self.busy = False
        if self.worker:
            self.worker.deleteLater()
        self.worker = None
        if not self.closing:
            self.refresh()
        else:
            self.shutdown_complete.emit()

    def set_active(self, active):
        if self.closing:
            return
        self.active = active
        if active:
            self.timer.start()
            self.scan()
        else:
            self.timer.stop()
            if self.busy:
                self.worker.requestInterruption()
        self.refresh()

    def stop(self):
        self.closing = True
        self.timer.stop()
        if self.lab:
            self.lab.close()
        if self.worker:
            self.worker.requestInterruption()
        else:
            self.registry.db.close()

    def forget(self):
        item = self.selected()
        if not item or self.busy:
            return
        answer = W.QMessageBox.question(
            self,
            "Stop watching?",
            "Remove the local reference and its check history? The model file itself stays unchanged.",
            W.QMessageBox.StandardButton.Yes | W.QMessageBox.StandardButton.No,
            W.QMessageBox.StandardButton.No,
        )
        if answer == W.QMessageBox.StandardButton.Yes:
            self.registry.remove(item["id"])
            self.refresh()
            self.changed.emit("Unregistered", short(Path(item["path"]).name))

    def export(self):
        item = self.selected()
        if not item:
            return
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Export without the model path", "TraceLens_Check.json", "JSON (*.json)"
        )
        if not path:
            return
        out = Path(path)
        if out.suffix.lower() != ".json" or os.path.normcase(str(out.resolve())) in [
            e["path"] for e in self.items
        ]:
            W.QMessageBox.warning(self, "Choose a report path", "Choose a separate JSON file.")
            return
        try:
            with out.open("x", encoding="utf-8") as f:
                json.dump(self.registry.evidence(item), f, indent=2)
        except FileExistsError:
            W.QMessageBox.warning(self, "Choose a new name", "Export requires a new filename.")
        except OSError as exc:
            W.QMessageBox.warning(self, "Could not export", str(exc))
