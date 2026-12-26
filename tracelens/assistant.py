"""A guided, local front end for TraceLens measurements."""

import json
import time
from pathlib import Path

from .insights import QUESTIONS, answer, topic
from .ui import INK, MUTED, Choice, Qt, W, button, card, label, layout, line, table


class Notices:
    def __init__(self, parent):
        self.parent = parent
        self.tray = None
        self.last = {}
        self.enabled = False
        self.target = 2

    def toggle(self, enabled):
        if enabled and (
            not W.QSystemTrayIcon.isSystemTrayAvailable()
            or not W.QSystemTrayIcon.supportsMessages()
        ):
            self.parent.details(
                "Desktop notifications",
                "Desktop notifications are unavailable here. The dashboard still records events.",
            )
            return False
        if enabled and self.tray is None:
            self.tray = W.QSystemTrayIcon(self.parent.windowIcon(), self.parent)
            self.tray.setToolTip("TraceLens")
            self.tray.messageClicked.connect(self.open)
            self.tray.activated.connect(
                lambda why: self.open()
                if why == W.QSystemTrayIcon.ActivationReason.Trigger
                else None
            )
        self.enabled = enabled
        if self.tray:
            self.tray.setVisible(enabled)
        return True

    def open(self):
        self.parent.showNormal()
        self.parent.navigate(self.target)
        self.parent.raise_()
        self.parent.activateWindow()

    def send(self, key, title, detail, target=2):
        now = time.monotonic()
        if not self.enabled or now - self.last.get(key, -1000) < 60:
            return
        self.last[key] = now
        self.target = target
        self.tray.showMessage(
            "TraceLens  •  " + title, detail, W.QSystemTrayIcon.MessageIcon.Information, 6500
        )


class Guide(W.QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.apps = []
        self.starts = None
        self.days = []
        self.changed = []
        self.kind = "slow"
        self.stamp = ""
        self.values = {}
        self.setWidgetResizable(True)
        page = W.QWidget()
        page.setObjectName("Root")
        page.setMinimumSize(805, 615)
        self.setWidget(page)
        box = layout(page, margin=18, gap=12)
        head = line(box)
        head.addWidget(label("Ask TraceLens", 23, INK, 700))
        self.time = label("Waiting for activity", 12, MUTED)
        head.addWidget(self.time)
        head.addStretch()
        self.notify = W.QCheckBox("Desktop alerts")
        self.notify.setToolTip(
            "Optional notifications for this session. Names and file paths stay out of pop-ups."
        )
        self.notify.toggled.connect(self.toggle_notify)
        head.addWidget(self.notify)
        self.locale = Choice()
        self.locale.addItems(["English", "ગુજરાતી", "हिन्दी"])
        self.locale.setAccessibleName("Assistant language")
        head.addWidget(self.locale)
        pane, b = card(16, 9)
        box.addWidget(pane)
        question = line(b, 6)
        self.ask = W.QLineEdit()
        self.ask.setClearButtonEnabled(True)
        self.ask.setMaxLength(250)
        self.ask.returnPressed.connect(self.query)
        question.addWidget(self.ask, 1)
        self.submit = button("Ask", self.query, "Primary")
        question.addWidget(self.submit)
        quick = line(b, 6)
        self.quick = {}
        for k in ("slow", "ram", "net", "alert"):
            self.quick[k] = button("", lambda _, v=k: self.choose(v))
            quick.addWidget(self.quick[k])
        quick.addStretch()
        self.response = label("", 15, INK, 600, True)
        self.response.setMinimumHeight(64)
        self.response.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b.addWidget(self.response)
        self.hint = label("", 12, MUTED, 400, True)
        b.addWidget(self.hint)
        pane, b = card(15, 8)
        box.addWidget(pane, 1)
        row = line(b)
        self.section = Choice()
        self.section.addItems(["App activity", "Startup entries", "Daily reports"])
        row.addWidget(self.section)
        self.rank = Choice()
        self.rank.addItems(["Highest CPU", "Most memory", "Most I/O", "Most TCP connections"])
        row.addWidget(self.rank)
        row.addStretch()
        self.save = button("Export day", self.export_day)
        row.addWidget(self.save)
        self.view = W.QStackedWidget()
        self.view.setMinimumHeight(140)
        self.app_table = table(
            ["App name", "Processes", "CPU", "RAM", "I/O per sec", "TCP"],
            [0, 103, 82, 106, 117, 72],
        )
        self.start_table = table(["Source", "Entry name", "Status"], [180, 0, 180])
        self.day_table = table(
            ["Date", "Samples", "Scored", "Flagged", "CPU avg", "RAM avg", "File changes"],
            [0, 90, 84, 84, 103, 100, 118],
        )
        for tab in (self.app_table, self.start_table, self.day_table):
            tab.setMinimumHeight(125)
            self.view.addWidget(tab)
        b.addWidget(self.view, 1)
        self.note = label("", 12, MUTED, 400, True)
        b.addWidget(self.note)
        self.section.currentIndexChanged.connect(self.change)
        self.rank.currentIndexChanged.connect(self.populate)
        self.locale.currentIndexChanged.connect(self.translate)
        self.change(0)
        self.translate()

    def toggle_notify(self, on):
        if not self.host.notices.toggle(on):
            self.notify.setChecked(False)

    def translate(self, *_):
        n = self.locale.currentIndex()
        self.ask.setPlaceholderText(
            (
                "Ask about CPU, memory, disk, internet, files, startup or alerts…",
                "CPU, મેમરી, ડિસ્ક, ઇન્ટરનેટ, ફાઇલ કે એલર્ટ વિશે પૂછો…",
                "CPU, मेमोरी, डिस्क, इंटरनेट, फ़ाइल या अलर्ट के बारे में पूछें…",
            )[n]
        )
        self.submit.setText(("Ask", "પૂછો", "पूछें")[n])
        for k, w in self.quick.items():
            w.setText(QUESTIONS[k][n])
        self.hint.setText(
            (
                "Local readings and preset explanations. A busy app may be doing normal work.",
                "આ જવાબો તમારા કમ્પ્યુટરના આંકડા પર આધારિત છે. વધુ વપરાશ સામાન્ય પણ હોઈ શકે.",
                "ये जवाब आपके कंप्यूटर की रीडिंग पर आधारित हैं। ज़्यादा उपयोग सामान्य भी हो सकता है।",
            )[n]
        )
        self.update_answer()

    def choose(self, k):
        self.kind = k
        self.ask.clear()
        if k in ("cpu", "ram", "net", "disk", "slow"):
            self.section.setCurrentIndex(0)
            self.rank.setCurrentIndex({"ram": 1, "disk": 2, "net": 3}.get(k, 0))
        elif k == "startup":
            self.section.setCurrentIndex(1)
        self.update_answer()

    def query(self):
        self.choose(topic(self.ask.text()))

    def update_answer(self):
        w = self.host
        result = answer(
            self.kind,
            self.locale.currentIndex(),
            self.apps,
            self.values,
            w.cases[0] if w.cases else None,
            w.change_count,
            self.starts,
        )
        self.response.setText(result)
        self.time.setText(
            ("Updated  " + self.stamp if self.stamp else "Waiting for activity")
            if w.started
            else "Offline • last readings"
        )

    def activity(self, data):
        self.apps = data["rows"]
        self.stamp = data["stamp"]
        self.starts = data["startup"]
        if self.starts is not None:
            self.changed = [item for item in self.changed if item in self.starts]
        if data["changes"]:
            self.changed.extend(data["changes"])
            self.host.security_event(
                "Startup change",
                f"{len(data['changes'])} new startup entries observed. Review them in the Assistant.",
                6,
            )
        if self.isVisible():
            self.update_answer()
            self.populate()

    def change(self, idx):
        self.view.setCurrentIndex(idx)
        self.rank.setVisible(idx == 0)
        self.save.setVisible(idx == 2)
        self.populate()

    def populate(self, *_):
        idx = self.section.currentIndex()
        if idx == 0:
            col = self.rank.currentIndex() + 2
            rows = sorted(
                self.apps, key=lambda r: (r[col] is None, -(r[col] or 0), r[0].casefold())
            )

            def fmt(v, scale=1, unit=""):
                return "—" if v is None else f"{v / scale:.1f}{unit}"

            self.app_table.model().put(
                [
                    (
                        name,
                        str(n),
                        fmt(cpu, 1, "%"),
                        fmt(ram, 2**20, " MiB"),
                        fmt(io, 2**20, " MiB"),
                        str(tcp) if tcp is not None else "—",
                    )
                    for name, n, cpu, ram, io, tcp in rows
                ]
            )
            self.note.setText(
                "Grouped by app name. TCP counts established connections, not traffic volume. I/O includes cached operations. Shared memory may count twice. A dash means unavailable."
            )
        elif idx == 1:
            self.start_table.model().put(
                [
                    (
                        where,
                        name,
                        "New this session" if (where, name) in self.changed else "Observed",
                    )
                    for where, name in self.starts or []
                ]
            )
            self.note.setText(
                "Read-only • Visible Windows Run keys and Startup folders are checked every minute. Entries may be disabled."
                if self.starts is not None
                else "Waiting for Windows startup entries. This feature requires Windows."
            )
        else:
            old = self.day_table.currentIndex().row()
            self.day_table.model().put(
                [
                    (
                        r["date"],
                        str(r["samples"]),
                        str(r["scored"]),
                        str(r["flagged"]),
                        f"{r['cpu_avg']}%",
                        f"{r['ram_avg']}%",
                        str(r["changes"]),
                    )
                    for r in self.days
                ]
            )
            if self.days and not self.day_table.currentIndex().isValid():
                self.day_table.selectRow(max(0, min(old, len(self.days) - 1)))
            self.save.setEnabled(bool(self.days))
            self.note.setText(
                "Last 30 monitored days for this profile, from version 2.0. Flagged counts individual ML intervals. Select a date to export totals without names or paths."
            )

    def export_day(self):
        row = self.day_table.currentIndex().row()
        if not 0 <= row < len(self.days):
            return
        data = dict(self.days[row])
        path, _ = W.QFileDialog.getSaveFileName(
            self,
            "Export local daily report",
            "TraceLens_Day_" + data["date"] + ".json",
            "JSON (*.json)",
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            with Path(path).open("x", encoding="utf8") as f:
                json.dump(
                    dict(
                        schema="tracelens-day-v1",
                        summary=data,
                        scope="One local profile. CPU and memory averages in percent. Flagged seconds are statistical review requests.",
                    ),
                    f,
                    indent=2,
                )
        except OSError:
            W.QMessageBox.warning(self, "Could not save", "Choose a new name in a writable folder.")

    def reset(self):
        self.apps = []
        self.values = {}
        self.stamp = ""
        self.starts = None
        self.changed = []
        self.days = []
        self.populate()
        self.update_answer()
