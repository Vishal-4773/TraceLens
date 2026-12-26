"""Endpoint view with an independent model artifact watch list."""

import sqlite3
import time
from collections import deque
from dataclasses import replace
from pathlib import Path

from PySide6 import QtCore as C
from PySide6 import QtGui as G
from PySide6 import QtWidgets as W

from .assistant import Guide, Notices
from .background import MonitorBridge
from .comparison import Comparison
from .investigation import Case, Investigation
from .monitor import BASELINE, OPTIONAL, TARGET, TRAIN, WINDOW, book_path, clock
from .protection import Protection
from .triage import add_case, margin_text, priority
from .ui import (
    BLUE,
    INK,
    MUTED,
    ORANGE,
    RED,
    TEAL,
    VIOLET,
    Choice,
    Metric,
    Qt,
    button,
    card,
    event_color,
    icon,
    label,
    layout,
    line,
    stamp_text,
    table,
    theme,
    tone,
)
from .watch import WatchPanel


class Dashboard(W.QMainWindow):
    def __init__(self, folder, profile="default", audit=False, autostart=True):
        super().__init__()
        self.setWindowTitle("TraceLens 2.0.1  •  System activity")
        self.setWindowIcon(icon())
        self.folder, self.profile, self.audit = folder.expanduser().resolve(), profile, audit
        self.worker = self.pending_folder = None
        self.stopping = self.closing = self.failed = False
        self.proc_sort, self.proc_reverse, self.selected = 3, True, None
        self.filtered_procs = []
        self.process_list = []
        self.history = []
        self.feed = deque(maxlen=500)
        self.feed_dirty = True
        self.feed_filter = None
        self.nearby = deque(maxlen=100)
        self.cases = deque(maxlen=200)
        self.def_alerts = deque(maxlen=200)
        self.review_book = None
        self.saved_cases, self.visible_cases = [], []
        self.growth = (TRAIN, TRAIN, 0)
        self.channels = ()
        self.started = False
        self.change_count = 0
        self.baseline_n = 0
        self.setMinimumSize(860, 545)
        screen = W.QApplication.primaryScreen().availableGeometry()
        self.resize(min(1220, screen.width() - 36), min(812, screen.height() - 64))
        root = W.QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        self.container = layout(root)
        self._batch = False
        self._dirty = set()
        self._recent = {}
        self._flush = C.QTimer(self)
        self._flush.setSingleShot(True)
        self._flush.timeout.connect(self.flush_updates)
        self._last_pulse = time.monotonic()
        self._max_lag = self._last_switch = self._max_switch = 0.0
        self._tab_name = "Overview"
        self._pulse = C.QTimer(self)
        self._pulse.timeout.connect(self.pulse)
        self._pulse.start(200)
        self.notices = Notices(self)
        self.last_events = {}
        self.security_log = deque(maxlen=40)
        self.header()
        self.diagnostics = G.QShortcut(G.QKeySequence("F12"), self)
        self.diagnostics.activated.connect(self.show_timings)
        self.status.setToolTip("F12 shows dashboard response times for this session.")
        self.pages = W.QStackedWidget()
        self.container.addWidget(self.pages, 1)
        self.overview()
        self.process_page()
        self.alert_page()
        self.history_page()
        self.watch = WatchPanel(book_path().parent, self)
        self.pages.addWidget(self.watch)
        if self.watch.has_issue:
            self.tabs[4].setText("Model files  !")
        self.watch.changed.connect(self.model_event)
        self.watch.shutdown_complete.connect(self.finish_close)
        self.protection = Protection(parent=self)
        self.pages.addWidget(self.protection)
        self.protection.event.connect(self.installer_event)
        self.protection.idle.connect(self.finish_close)
        self.guide = Guide(self)
        self.pages.addWidget(self.guide)
        self.footer()
        self.navigate(0)
        self.update_folder()
        self.refresh_alerts()
        if autostart:
            C.QTimer.singleShot(0, self.start)

    def header(self):
        head = W.QFrame()
        head.setObjectName("Header")
        box = layout(head, False, gap=4)
        box.setContentsMargins(14, 13, 14, 13)
        mark = W.QLabel()
        mark.setPixmap(self.windowIcon().pixmap(31, 31))
        box.addWidget(mark)
        box.addWidget(label("TraceLens", 20, "white", 700))
        box.addSpacing(4)
        self.tabs = []
        for i, text in enumerate(
            ["Overview", "Processes", "Alerts", "History", "Model files", "Protection", "Assistant"]
        ):
            btn = button(text, lambda _=False, n=i: self.navigate(n), "Nav")
            btn.setCheckable(True)
            box.addWidget(btn)
            self.tabs.append(btn)
        box.addStretch(1)
        self.status = label("Starting", 12, "#bde7e0", 600)
        box.addWidget(self.status)
        box.addSpacing(8)
        self.toggle = button("Pause", self.toggle_run, "Primary")
        self.toggle.setMinimumWidth(85)
        box.addWidget(self.toggle)
        self.container.addWidget(head)
        self.problem = label("", 13, RED, 600, True)
        self.problem.setStyleSheet("background:#fff0ec;color:#9c3933;padding:9px 23px;")
        self.problem.hide()
        self.container.addWidget(self.problem)

    def footer(self):
        foot = W.QFrame()
        foot.setObjectName("Foot")
        row = layout(foot, False, gap=14)
        row.setContentsMargins(24, 7, 24, 7)
        row.addWidget(label("Watched folder", 12, MUTED, 600))
        self.folder_text = label("", 12)
        self.folder_text.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        self.folder_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.folder_text, 1)
        self.dark = W.QCheckBox("Dark mode")
        self.dark.setChecked(bool(W.QApplication.instance().property("night")))
        self.dark.toggled.connect(theme)
        row.addWidget(self.dark)
        self.open_button = button("Open folder", self.open_folder, "Link")
        row.addWidget(self.open_button)
        self.choose_button = button("Change folder", self.choose)
        row.addWidget(self.choose_button)
        self.container.addWidget(foot)

    def page(self, min_height=545, min_width=977):
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        body = W.QWidget()
        body.setMinimumSize(min_width, min_height)
        body.setObjectName("Root")
        box = layout(body, gap=14)
        box.setContentsMargins(24, 19, 24, 20)
        scroll.setWidget(body)
        self.pages.addWidget(scroll)
        return box

    def pulse(self):
        now = time.monotonic()
        self._max_lag = max(self._max_lag, now - self._last_pulse - 0.2)
        self._last_pulse = now

    def show_timings(self):
        self.pulse()
        self.details(
            "Dashboard timing",
            (
                f"Last tab handler ({self._tab_name})    {self._last_switch * 1000:.0f} ms\n"
                f"Slowest tab handler    {self._max_switch * 1000:.0f} ms\n"
                f"Longest UI timer delay    {self._max_lag * 1000:.0f} ms\n\n"
                "Times cover this session. Tab handlers exclude the wait before a click is delivered "
                "and the final screen paint. Sleep or a system pause can affect timer delay."
            ),
        )

    def navigate(self, index):
        started = time.monotonic()
        for i, btn in enumerate(self.tabs):
            btn.setChecked(index == i)
        self.pages.setCurrentIndex(index)
        if self.worker:
            if index == 1:
                self.worker.details.set()
            else:
                self.worker.details.clear()
        if index == 6:
            self.guide.update_answer()
            self.guide.populate()
        if index == 5:
            self.tabs[5].setText("Protection")
        if index == 0:
            self.refresh_feed()
        elif index == 1:
            self.refresh_processes()
        elif index == 2:
            if "alerts" in self._dirty:
                self._dirty.discard("alerts")
                self.refresh_alerts()
        elif index == 3:
            self.refresh_history()
        self._tab_name = self.tabs[index].text()
        self._last_switch = time.monotonic() - started
        self._max_switch = max(self._max_switch, self._last_switch)

    def overview(self):
        box = self.page(622, 810)
        box.setContentsMargins(15, 16, 15, 16)
        row = line(box)
        row.addWidget(label("System overview", 23, INK, 700))
        row.addStretch()
        self.last = label("Waiting for data", 12, MUTED)
        row.addWidget(self.last)
        self.period = Choice()
        self.period.addItems(["Last 60 seconds", "Last 5 minutes"])
        self.period.currentIndexChanged.connect(self.change_period)
        row.addWidget(self.period)
        self.compare_button = button("Compare readings", self.compare)
        row.addWidget(self.compare_button)
        row.addWidget(button("Ask TraceLens", lambda: self.navigate(6), "Primary"))
        cards = line(box, 9)
        self.metrics = []
        for title, color, pct in [
            ("CPU", TEAL, True),
            ("Memory", BLUE, True),
            ("Disk I/O", VIOLET, False),
            ("Network", ORANGE, False),
        ]:
            m = Metric(title, color, pct)
            self.metrics.append(m)
            cards.addWidget(m, 1)
        self.comparison = Comparison(self, self.metrics)
        lower = W.QHBoxLayout()
        lower.setSpacing(14)
        box.addLayout(lower, 1)
        pane, stack = card()
        lower.addWidget(pane, 7)
        row = line(stack)
        row.addWidget(label("Recent activity", 16, INK, 650))
        row.addStretch()
        self.kind = Choice()
        self.kind.addItems(
            [
                "All events",
                "App",
                "File",
                "Audit",
                "MSI",
                "ML",
                "Defender",
                "Model",
                "Installer",
                "System",
                "Review",
            ]
        )
        self.kind.currentIndexChanged.connect(self.refresh_feed)
        row.addWidget(self.kind)
        self.search = W.QLineEdit()
        self.search.setPlaceholderText("Filter events…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(92)
        self.search.setMaximumWidth(169)
        self.search.textChanged.connect(self.refresh_feed)
        row.addWidget(self.search)
        self.events = table(["Time", "Source", "Event", "Details"], [88, 88, 119, 0], event_color)
        self.events.doubleClicked.connect(lambda index: self.show_event(self.events, index))
        stack.addWidget(self.events, 1)
        self.feed_count = label("Activity will appear here.", 12, MUTED)
        stack.addWidget(self.feed_count)
        right = W.QVBoxLayout()
        right.setSpacing(12)
        lower.addLayout(right, 4)
        pane, b = card(16, 8)
        right.addWidget(pane, 1)
        row = line(b)
        row.addWidget(label("ML activity", 16, INK, 650))
        row.addStretch()
        self.model_badge = label("Starting")
        tone(self.model_badge, TEAL, "#e0f5ed")
        row.addWidget(self.model_badge)
        self.ml_title = label("Building a baseline", 14, INK, 600)
        b.addWidget(self.ml_title)
        self.progress = W.QProgressBar()
        self.progress.setRange(0, BASELINE)
        self.progress.setTextVisible(False)
        b.addWidget(self.progress)
        self.model_text = label("One ML reading per second.", 12, MUTED, 400, True)
        b.addWidget(self.model_text)
        self.grow = W.QCheckBox("Grow baseline with typical activity")
        self.grow.setToolTip(
            "Pause or resume adding typical samples after the initial fit. Applies until exit."
        )
        self.grow.setChecked(True)
        self.grow.toggled.connect(self.set_growth)
        b.addWidget(self.grow)
        b.addStretch()
        self.ml_link = button("View ML alerts", self.open_reviews, "Link")
        b.addWidget(self.ml_link, 0, Qt.AlignmentFlag.AlignLeft)
        pane, b = card(16, 8)
        right.addWidget(pane, 1)
        row = line(b)
        row.addWidget(label("Microsoft Defender", 16, INK, 650))
        row.addStretch()
        self.defender_badge = label("Checking")
        row.addWidget(self.defender_badge)
        self.defender_text = label("Connecting to the Windows event log.", 12, MUTED, 400, True)
        b.addWidget(self.defender_text)
        b.addStretch()
        self.def_link = button("View Defender alerts", lambda: self.navigate(2), "Link")
        links = line(b)
        links.addWidget(self.def_link)
        links.addStretch()
        links.addWidget(button("Check installer", lambda: self.navigate(5), "Link"))

    def process_page(self):
        box = self.page()
        row = line(box)
        row.addWidget(label("Running processes", 23, INK, 700))
        self.process_count = label("", 13, MUTED)
        row.addWidget(self.process_count)
        row.addStretch()
        self.proc_search = W.QLineEdit()
        self.proc_search.setClearButtonEnabled(True)
        self.proc_search.setPlaceholderText("Search by name or PID")
        self.proc_search.setMinimumWidth(255)
        self.proc_search.textChanged.connect(self.refresh_processes)
        row.addWidget(self.proc_search)
        pane, b = card()
        box.addWidget(pane, 1)
        self.process_table = table(
            ["Process", "PID", "CPU", "Memory", "Parent PID", "Status", "Started"],
            [0, 85, 92, 118, 110, 110, 157],
        )
        h = self.process_table.horizontalHeader()
        h.setSectionsClickable(True)
        h.setSortIndicatorShown(True)
        h.setSortIndicator(3, Qt.SortOrder.DescendingOrder)
        h.sectionClicked.connect(self.sort_processes)
        self.process_table.selectionModel().selectionChanged.connect(self.select_process)
        b.addWidget(self.process_table, 1)
        b.addWidget(
            label(
                "Details load while this tab is open. CPU needs two samples. A dash means unavailable.",
                12,
                MUTED,
            )
        )
        pane, b = card(15, 6)
        box.addWidget(pane)
        self.process_name = label("Select a process to inspect it", 15, INK, 650)
        self.process_name.setWordWrap(True)
        b.addWidget(self.process_name)
        self.process_info = label(
            "Click a column heading to sort. Windows may limit details for protected processes.",
            13,
            MUTED,
            400,
            True,
        )
        b.addWidget(self.process_info)

    def alert_page(self):
        box = self.page(552)
        row = line(box)
        row.addWidget(label("Alert center", 23, INK, 700))
        row.addStretch()
        row.addWidget(label("Most recent first", 12, MUTED))
        from .evaluation import open_demo

        self.quality_button = button("Alert quality lab", lambda: open_demo(self), "Primary")
        self.security_button = button("Watch signals  0", self.show_security, "Link")
        self.security_button.setToolTip("File bursts, process starts and startup entry changes")
        row.addWidget(self.security_button)
        row.addWidget(self.quality_button)
        pane, b = card()
        box.addWidget(pane, 1)
        row = line(b)
        row.addWidget(label("Microsoft Defender events  ·  Current session", 16, INK, 650))
        row.addStretch()
        self.def_count = label("Checking", 12, MUTED)
        row.addWidget(self.def_count)
        self.log_help = button("What counts?", self.explain_defender, "Link")
        row.addWidget(self.log_help)
        self.def_note = label("Checking the event log.", 12, MUTED, 400, True)
        b.addWidget(self.def_note)
        self.def_table = table(
            ["Time", "Event ID", "Details"],
            [105, 110, 0],
            lambda r, c: RED if c == 1 and r[1] != "1117" else None,
        )
        self.def_table.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Ignored)
        self.def_table.setMinimumHeight(80)
        self.def_table.doubleClicked.connect(lambda i: self.show_event(self.def_table, i))
        b.addWidget(self.def_table, 1)
        self.def_empty = label("", 15, INK, 600, True)
        self.def_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.def_empty.setMinimumHeight(80)
        b.addWidget(self.def_empty, 1)
        b.addWidget(
            label(
                "Verify actions in Windows Security › Protection history. An action record alone cannot confirm removal.",
                12,
                MUTED,
                400,
                True,
            )
        )
        pane, b = card()
        box.addWidget(pane, 1)
        row = line(b)
        row.addWidget(label("ML activity to review", 16, INK, 650))
        row.addStretch()
        self.review_count = label("0 intervals", 12, MUTED)
        row.addWidget(self.review_count)
        self.review_filter = Choice()
        self.review_filter.addItems(
            ["Session groups", "Unreviewed", "Saved reviews", "Review queue", "Single lows"]
        )
        self.review_filter.setCurrentIndex(3)
        self.review_filter.setToolTip(
            "Review queue shows unreviewed Medium, High and repeated Low groups. Choose Unreviewed for all pending groups."
        )
        self.review_filter.currentIndexChanged.connect(self.refresh_alerts)
        row.addWidget(self.review_filter)
        b.addWidget(
            label(
                "The queue includes Medium, High and repeated Low alerts. Choose Single lows for isolated spikes or Unreviewed for all pending groups.",
                12,
                MUTED,
                400,
                True,
            )
        )
        self.ml_table = table(
            ["Latest", "Priority", "Count", "Peak", "Review", "Activity compared with baseline"],
            [146, 87, 68, 84, 124, 0],
            lambda r, c: {"High": RED, "Medium": ORANGE, "Low": TEAL}.get(r[1]) if c == 1 else None,
        )
        self.ml_table.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Ignored)
        self.ml_table.setMinimumHeight(80)
        self.ml_table.doubleClicked.connect(self.investigate)
        self.ml_table.selectionModel().selectionChanged.connect(self.review_selection_changed)
        b.addWidget(self.ml_table, 1)
        actions = line(b)
        actions.addWidget(
            label(
                "Select a group or double-click it. * marks an approved training sample.", 12, MUTED
            )
        )
        actions.addStretch()
        self.open_selected = button("Open review", self.open_selection, "Primary")
        self.open_selected.setEnabled(False)
        actions.addWidget(self.open_selected)

    def review_selection_changed(self, *_):
        self.open_selected.setEnabled(bool(self.ml_table.selectionModel().selectedRows()))

    def open_selection(self):
        rows = self.ml_table.selectionModel().selectedRows()
        if rows:
            self.investigate(rows[0])

    def history_page(self):
        box = self.page()
        row = line(box)
        row.addWidget(label("Measurement history", 23, INK, 700))
        row.addStretch()
        self.history_count = label("", 12, MUTED)
        row.addWidget(self.history_count)
        self.history_filter = Choice()
        self.history_filter.addItems(["All intervals", "Review only", "Typical only", "Learning"])
        self.history_filter.currentIndexChanged.connect(self.refresh_history)
        row.addWidget(self.history_filter)
        self.evaluation_button = button("Evaluate history", self.evaluate_history)
        row.addWidget(self.evaluation_button)
        pane, b = card()
        box.addWidget(pane, 1)
        self.history_table = table(
            ["Local time", "ML result", "Margin", "CPU", "RAM", "Starts", "Exits", "Changes"],
            [158, 0, 94, 83, 83, 75, 75, 88],
            lambda r, c: ORANGE if c == 1 and r[1] == "REVIEW" else None,
        )
        self.history_table.doubleClicked.connect(self.history_detail)
        b.addWidget(self.history_table, 1)
        b.addWidget(
            label(
                "Double-click for I/O rates. Evaluate history includes all scored rows from the last 200 intervals, across all filters.",
                12,
                MUTED,
                400,
                True,
            )
        )
        self.where = label("", 12, MUTED, 400, True)
        self.where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.where)

    def evaluate_history(self):
        from .evaluation import export_live

        entries = list(self.history)
        if not any(entry[3] is not None for entry in entries):
            W.QMessageBox.information(
                self, "Learning", "Wait for a scored interval after the baseline is ready."
            )
            return
        file, _ = W.QFileDialog.getSaveFileName(
            self,
            "Save local scores, activity counts and times for labeling",
            "TraceLens_Local.html",
            "HTML report (*.html)",
        )
        if not file:
            return
        path = Path(file)
        if path.suffix.lower() != ".html":
            path = Path(str(path) + ".html")
        try:
            export_live(path, entries)
        except (OSError, ValueError) as exc:
            W.QMessageBox.warning(self, "Report not saved", f"Choose a new filename. {exc}")
            return
        if not G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(path.resolve()))):
            W.QMessageBox.information(self, "Report saved", "Open the saved HTML in a browser.")

    def compare(self):
        self.comparison.show()
        self.comparison.raise_()
        self.comparison.activateWindow()

    def change_period(self, index):
        for m in self.metrics:
            m.graph.span = 60 if index == 0 else 300
            m.graph.update()

    def open_reviews(self):
        self.review_filter.setCurrentIndex(3)
        self.navigate(2)

    def set_growth(self, enabled):
        if self.worker is not None:
            if enabled:
                self.worker.freeze.clear()
            else:
                self.worker.freeze.set()

    def load_reviews(self, rows=None):
        self.saved_cases = []
        if self.review_book is not None:
            try:
                self.saved_cases = [
                    Case(events=[], closed=True, archived=True, **r)
                    for r in (self.review_book.records() if rows is None else rows)
                ]
            except (OSError, sqlite3.Error, ValueError):
                self.log_line(clock(), "ML", "Storage", "Saved reviews are unavailable.")
        self.refresh_alerts()

    def investigate(self, index):
        if not index.isValid() or index.row() >= len(self.visible_cases):
            return
        case = self.visible_cases[index.row()]
        book = self.review_book
        if book is None:
            return
        case.closed = True
        dialog = Investigation(replace(case), self)
        try:
            while dialog.exec() == W.QDialog.DialogCode.Accepted:
                if self.review_book is not book:
                    W.QMessageBox.warning(
                        self, "Profile changed", "Reopen the review in the current profile."
                    )
                    return
                try:
                    book.save(dialog.case)
                except (OSError, sqlite3.Error, ValueError) as exc:
                    W.QMessageBox.warning(self, "Review could not be saved", str(exc))
                    continue
                for current in self.cases:
                    if current.uid == case.uid:
                        current.feedback = dialog.case.feedback
                        current.approved = dialog.case.approved
                if self.worker is not None:
                    self.worker.reload_reviews.set()
                self.load_reviews()
                break
        finally:
            dialog.deleteLater()

    def log_line(self, stamp, source, action, text):
        if source in {"App", "File", "Audit", "MSI", "Defender", "Installer", "Model"}:
            self.nearby.append((stamp, source, action, text))
        if action == "Monitor" and "Interval skipped" in text:
            self.nearby.clear()
        self.feed.appendleft((stamp, source, action, text))
        self.feed_dirty = True

    def refresh_feed(self, *_):
        if self._batch:
            self._dirty.add("feed")
            return
        group = self.kind.currentText()
        term = self.search.text().strip().casefold()
        if self.pages.currentIndex() != 0:
            return
        if self.feed_dirty or self.feed_filter != (group, term):
            rows = [
                r
                for r in self.feed
                if (group == "All events" or group == r[1])
                and (not term or term in " ".join(r).casefold())
            ]
            self.events.model().put(rows)
            self.feed_dirty = False
            self.feed_filter = (group, term)
        self.feed_count.setText(
            f"{self.events.model().rowCount()} shown   •   {len(self.process_list)} processes   •   "
            f"{self.change_count} file changes   •   Double-click for details"
        )

    def refresh_alerts(self, *_):
        if self._batch:
            self._dirty.add("alerts")
            return
        selection = self.ml_table.selectionModel().selectedRows()
        selected_uid = None
        if selection and selection[0].row() < len(self.visible_cases):
            selected_uid = self.visible_cases[selection[0].row()].uid
        self.def_table.model().put(list(self.def_alerts))
        pending = [c for c in self.cases if c.feedback == "Unreviewed"]
        # Only change presentation. Keep every group available for human review.
        queue, singles = [], []
        for case in pending:
            if case.intervals == 1 and priority(case.score) == "Low":
                singles.append(case)
            else:
                queue.append(case)
        self.visible_cases = (list(self.cases), pending, self.saved_cases, queue, singles)[
            self.review_filter.currentIndex()
        ]
        self.ml_table.model().put(
            [
                (
                    c.last_stamp or c.stamp,
                    priority(c.score),
                    str(c.intervals),
                    margin_text(c.score),
                    c.feedback + (" *" if c.approved else ""),
                    c.context,
                )
                for c in self.visible_cases
            ]
        )
        if selected_uid:
            target = next(
                (i for i, c in enumerate(self.visible_cases) if c.uid == selected_uid), None
            )
            if target is None:
                self.ml_table.clearSelection()
            elif not self.ml_table.selectionModel().isRowSelected(target, C.QModelIndex()):
                self.ml_table.selectRow(target)
        self.review_selection_changed()
        self.show_log_state()
        intervals = sum(c.intervals for c in self.visible_cases)
        if self.review_filter.currentIndex() == 3:
            self.review_count.setText(f"{len(queue)} queued  ·  {len(singles)} single low spikes")
        else:
            self.review_count.setText(f"{len(self.visible_cases)} groups  ·  {intervals} intervals")
        self.ml_link.setText(f"Review queue  ({len(queue)})    →")
        total = len(self.def_alerts) + len(queue) + len(self.security_log)
        self.tabs[2].setText("Alerts" if not total else f"Alerts  {total}")

    def explain_defender(self):
        answers = (
            "TraceLens listens for new Microsoft Defender Antivirus records while monitoring is running. It does not import earlier records or count SmartScreen warnings.\n\n1116  Detection\n1117  Action logged\n1118 / 1119  Action errors\n\nThe table keeps up to 200 recent entries. Zero means no matching entries were displayed. It cannot confirm the PC is safe. Check Windows Security → Protection history. ML reviews are separate.",
            "TraceLens ચાલુ હોય ત્યારે Microsoft Defender Antivirusની નવી ઘટનાઓ અહીં દેખાય છે. અગાઉની ઘટનાઓ કે SmartScreenની ચેતવણી અહીં ગણાતી નથી.\n\n1116  જોખમ મળ્યું\n1117  કાર્યવાહી નોંધાઈ\n1118 / 1119  કાર્યવાહીમાં ભૂલ\n\nઅહીં વધુમાં વધુ 200 નોંધ દેખાય છે. 0 એટલે આ પ્રકારની કોઈ નોંધ દેખાઈ નથી. એથી PC સુરક્ષિત હોવાની ખાતરી મળતી નથી. Windows Security → Protection history તપાસો. ML alerts અલગ છે.",
            "यहाँ निगरानी चालू होने के बाद की Microsoft Defender Antivirus की नई घटनाएँ दिखती हैं। पुरानी घटनाएँ और SmartScreen की चेतावनियाँ इसमें नहीं गिनी जातीं।\n\n1116  खतरा मिला\n1117  कार्रवाई दर्ज हुई\n1118 / 1119  कार्रवाई में त्रुटि\n\nयह सूची अधिकतम 200 रिकॉर्ड दिखाती है। 0 का मतलब है कि ऐसी कोई घटना नहीं दिखी। इससे कंप्यूटर सुरक्षित होने की पुष्टि नहीं होती। Windows Security → Protection history देखें। ML अलर्ट अलग हैं।",
        )
        self.details(
            "Microsoft Defender  •  Current session", answers[self.guide.locale.currentIndex()]
        )

    def show_log_state(self):
        count = len(self.def_alerts)
        if self.failed:
            badge, text, empty = (
                "Stopped",
                "Monitoring stopped. Check the error above and retry.",
                "No live Defender readings.",
            )
        elif self.stopping:
            badge, text, empty = "Stopping", "Monitoring is stopping.", "No new Defender readings."
        elif not self.started:
            if self.worker is not None or self.status.text() == "Starting":
                badge, text, empty = (
                    "Connecting",
                    "Checking Windows event log access…",
                    "Waiting for the event log.",
                )
            else:
                badge, text, empty = (
                    "Paused",
                    "Monitoring is paused. Resume to listen for new events.",
                    "No live Defender readings.",
                )
        elif "Defender" not in self.channels:
            badge, text, empty = (
                "Unavailable",
                "TraceLens cannot read the Defender log. Check Windows Security directly.",
                "Event count unavailable.",
            )
        else:
            badge = "Listening"
            text = "Listening for new detections and actions only. ML alerts and SmartScreen warnings are separate."
            empty = "No matching Defender events received this session."
        live = badge == "Listening"
        tone(
            self.defender_badge,
            *(
                (TEAL, "#e0f5ed")
                if live
                else (ORANGE, "#fff0db")
                if badge in ("Unavailable", "Stopped")
                else (MUTED, "#eaf0f4")
            ),
        )
        self.defender_text.setText(text if count or not live else empty)
        self.defender_badge.setText(badge)
        self.def_note.setText(text)
        self.def_table.setVisible(bool(count))
        self.def_empty.setVisible(not count)
        self.def_empty.setText(empty)
        suffix = f"  ·  {count} shown" if count or live else ""
        self.def_count.setText(badge + suffix)
        self.def_link.setText(f"Defender events  ({count})    →" if live else "View event log    →")

    def show_baseline(self, n, state="", score=None):
        if self._batch:
            self._recent["baseline"] = (n, state, score)
            return
        self.baseline_n = n
        self.progress.setValue(n)
        self.progress.setVisible(n < BASELINE)
        reviewing = state == "REVIEW"
        ready = state in ("BASELINE READY", "Typical", "REVIEW")
        tone(self.model_badge, ORANGE if reviewing else TEAL, "#fff0db" if reviewing else "#e0f5ed")
        if ready:
            self.model_badge.setText(
                "Review" if reviewing else ("Typical" if score is not None else "Ready")
            )
            self.ml_title.setText(
                "Baseline ready" if score is None else f"Last margin   {margin_text(score)}"
            )
            collected, stage, approved = self.growth
            text = (
                f"Model uses {stage} one-second samples + {approved} approved. "
                f"Collected {collected}/{TARGET}."
            )
        else:
            self.model_badge.setText("Learning")
            self.ml_title.setText(f"{n} of {BASELINE} intervals collected")
            seconds = (BASELINE - n) * WINDOW
            text = (
                f"Use your PC normally. About {seconds}s left at one sample per second."
                if seconds
                else "Waiting for more varied activity before training."
            )
        self.model_text.setText(text)

    def show_event(self, t, index):
        if index.isValid():
            r = t.model().rows[index.row()]
            self.details(
                "Event details",
                "\n\n".join(str(k) + "   " + str(v) for k, v in zip(t.model().headings, r)),
            )

    def details(self, title, text):
        box = W.QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.exec()

    def refresh_history(self, *_):
        if self._batch:
            self._dirty.add("history")
            return
        if self.pages.currentIndex() != 3:
            return
        wanted = self.history_filter.currentIndex()
        self.history_rows = []
        rows = []
        for r in self.history:
            stamp, d, state, score = r
            if (
                wanted == 1
                and state != "REVIEW"
                or wanted == 2
                and state != "Typical"
                or wanted == 3
                and score is not None
            ):
                continue
            self.history_rows.append(r)
            rows.append(
                [
                    stamp,
                    state,
                    "—" if score is None else margin_text(score),
                    f"{d.get('CPU %', 0):.1f}%",
                    f"{d.get('RAM %', 0):.1f}%",
                    str(d.get("starts", 0)),
                    str(d.get("exits", 0)),
                    str(d.get("folder changes", 0)),
                ]
            )
        self.history_count.setText(f"{len(rows)} intervals")
        self.history_table.model().put(rows)

    def history_detail(self, index):
        if not index.isValid() or not 0 <= index.row() < len(self.history_rows):
            return
        stamp, values, state, margin = self.history_rows[index.row()]
        score = "—" if margin is None else margin_text(margin)
        lines = [stamp, state, "Margin   " + score, ""]
        lines.extend(f"{k}     {v:g}" for k, v in values.items())
        self.details("Interval details", "\n".join(lines))

    def sort_processes(self, col):
        self.proc_reverse = not self.proc_reverse if col == self.proc_sort else col in (2, 3)
        self.proc_sort = col
        self.process_table.horizontalHeader().setSortIndicator(
            col, Qt.SortOrder.DescendingOrder if self.proc_reverse else Qt.SortOrder.AscendingOrder
        )
        self.refresh_processes()

    def refresh_processes(self, *_):
        if self._batch:
            self._dirty.add("processes")
            return
        term = self.proc_search.text().casefold().strip()
        raw = [
            r for r in self.process_list if not term or term in r[0].casefold() or term in str(r[1])
        ]
        c = self.proc_sort
        known = [r for r in raw if r[c] is not None]
        known.sort(
            key=lambda r: r[c].casefold() if isinstance(r[c], str) else r[c],
            reverse=self.proc_reverse,
        )
        self.filtered_procs = known + [r for r in raw if r[c] is None]
        rows, current = [], -1
        for idx, (name, pid, cpu, mem, ppid, status, born) in enumerate(self.filtered_procs):
            if (pid, born) == self.selected:
                current = idx
            rows.append(
                [
                    name,
                    str(pid),
                    "—" if cpu is None else f"{cpu:.1f}%",
                    "—" if mem is None else f"{mem / 1048576:,.1f} MiB",
                    "—" if ppid is None else str(ppid),
                    status,
                    stamp_text(born),
                ]
            )
        table = self.process_table
        scroll = table.verticalScrollBar()
        pos = scroll.value()
        self.process_count.setText(f"{len(rows)} of {len(self.process_list)} visible")
        table.model().put(rows)
        if current >= 0:
            table.selectRow(current)
            self.select_process()
        elif self.selected:
            self.process_name.setText("Process exited or hidden by this filter")
            self.process_info.setText("Choose a visible process to inspect its current details.")
        scroll.setValue(pos)

    def select_process(self, *_):
        selection = self.process_table.selectionModel().selectedRows()
        if selection and selection[0].row() < len(self.filtered_procs):
            i = selection[0].row()
            record = self.filtered_procs[i]
            self.selected = (record[1], record[6])
            row = self.process_table.model().rows[i]
            parent = next(
                (
                    p[0]
                    for p in self.process_list
                    if p[1] == record[4] and p[6] and record[6] and p[6] <= record[6]
                ),
                "Unavailable",
            )
            self.process_name.setText(f"{row[0]}    /    PID {row[1]}")
            self.process_info.setText(
                f"Parent  {parent} (PID {row[4]})     •     Started  {row[6]}     •     "
                f"CPU  {row[2]}     •     Memory  {row[3]}     •     {row[5]}"
            )

    def update_folder(self):
        self.folder_text.setText(str(self.folder))
        self.folder_text.setToolTip(
            "Only direct files are watched. Use --audit for existing 4663 records."
        )
        self.where.setText(
            f"Local SQLite history    /    {book_path()}\n"
            f"Profile    {self.profile}     •     Baselines depend on the folder and available counters."
        )

    def open_folder(self):
        if not self.folder.is_dir() or not G.QDesktopServices.openUrl(
            C.QUrl.fromLocalFile(str(self.folder))
        ):
            self.details("Watched folder", f"Open this folder in File Explorer:\n{self.folder}")

    def choose(self):
        picked = W.QFileDialog.getExistingDirectory(
            self, "Choose a local folder to watch", str(self.folder)
        )
        if not picked:
            return
        path = Path(picked).resolve()
        if path == self.folder:
            return
        if path == book_path().parent.resolve():
            self.details(
                "Choose another folder", "The TraceLens history folder cannot monitor itself."
            )
            return
        self.pending_folder = path
        if self.worker:
            self.stop()
        else:
            self.switch_folder()

    def switch_folder(self):
        self.protection.auto.setChecked(False)
        self.folder, self.pending_folder = self.pending_folder, None
        self.update_folder()
        self.feed.clear()
        self.feed_dirty = True
        self.review_book = None
        self.saved_cases = []
        self.review_filter.setCurrentIndex(3)
        self.cases.clear()
        self.last_events.clear()
        self.security_log.clear()
        self.security_button.setText("Watch signals  0")
        self.change_count = 0
        self.selected = None
        self.process_name.setText("Select a process to inspect it")
        self.process_info.setText("Click a column heading to sort.")
        self.search.clear()
        self.kind.setCurrentIndex(0)
        self.proc_search.clear()
        self.history = []
        self.process_list = []
        self.refresh_alerts()
        self.refresh_history()
        self.refresh_processes()
        self.refresh_feed()
        self.show_baseline(0)
        self.start()

    def start(self):
        if self.worker is not None or self.closing:
            return
        self.failed = self.stopping = False
        self.problem.hide()
        self.status.setText("Starting")
        self.toggle.setText("Pause")
        self.toggle.setEnabled(True)
        self.choose_button.setEnabled(True)
        self.last.setText("Waiting for data")
        self.model_text.setText("Loading the ML model in the background…")
        self.comparison.reset()
        self.nearby.clear()
        for m in self.metrics:
            m.graph.values.clear()
            m.graph.update()
            m.value.setText("—")
            m.caption.setText("Waiting for first sample")
        for case in self.cases:
            case.closed = True
        self.guide.reset()
        self.worker = MonitorBridge(self.folder, self.profile, self.audit)
        self.show_log_state()
        self.set_growth(self.grow.isChecked())
        if self.pages.currentIndex() == 1:
            self.worker.details.set()
        self.worker.packet.connect(self.receive_live)
        self.worker.finished.connect(self.stopped)
        self.worker.start()

    def toggle_run(self):
        if self.worker is None:
            self.start()
        else:
            self.stop()

    def stop(self):
        if not self.worker:
            return
        self.protection.reset_pending()
        self.watch.set_active(False)
        self.stopping = True
        self.toggle.setEnabled(False)
        self.choose_button.setEnabled(False)
        self.status.setText("Stopping")
        self.show_log_state()
        self.worker.cancel.set()

    @C.Slot()
    def stopped(self):
        self.flush_updates()
        past = self.worker
        self.worker = None
        if past:
            past.deleteLater()
        self.stopping = self.started = False
        self.protection.reset_pending()
        self.watch.set_active(False)
        self.toggle.setEnabled(True)
        self.choose_button.setEnabled(True)
        self.toggle.setText("Retry" if self.failed else "Resume")
        self.status.setText("Stopped" if self.failed else "Paused")
        self.comparison.fresh.setText("Paused  ·  Last readings")
        self.model_text.setText("Collection is paused. Completed intervals are saved locally.")
        self.show_log_state()
        self.last.setText("Monitoring stopped" if self.failed else "Paused  •  Last readings")
        if self.closing:
            C.QTimer.singleShot(0, self.close)
        elif self.pending_folder:
            self.switch_folder()

    def security_event(self, title, detail, target=2):
        now = time.monotonic()
        if now - self.last_events.get(title, -1000) < 60:
            return
        self.last_events[title] = now
        self.security_log.appendleft((clock(), title, detail))
        self.log_line(clock(), "Review", title, detail)
        self.security_button.setText(f"Watch signals  {len(self.security_log)}")
        self.notices.send(title, title, detail, target)
        self.refresh_alerts()
        self.refresh_feed()

    def show_security(self):
        viewed = list(self.security_log)
        text = "\n\n".join(f"{t}   {name}\n{why}" for t, name, why in self.security_log)
        self.details(
            "Local watch signals",
            text
            or "No recent signals. Watches for rapid file modifications, bursts of process starts and new startup entries. These checks do not identify malware.",
        )
        for entry in viewed:
            if entry in self.security_log:
                self.security_log.remove(entry)
        self.security_button.setText(f"Watch signals  {len(self.security_log)}")
        self.refresh_alerts()

    def installer_event(self, status, name):
        if status in ("BLOCKED", "HELD"):
            self.notices.send(
                "installer", "Installer " + status.lower(), "Open Protection for the checks.", 5
            )
        self.log_line(clock(), "Installer", status, name)
        if status in ("HELD", "BLOCKED") and self.pages.currentIndex() != 5:
            self.tabs[5].setText("Protection !")
        self.refresh_feed()

    def model_event(self, status, name):
        if status in ("Changed", "Missing"):
            self.notices.send(
                "model",
                "Model file needs review",
                "Open Model files to inspect its fingerprint.",
                4,
            )
        self.log_line(clock(), "Model", status, name)
        self.refresh_feed()
        self.tabs[4].setText("Model files  !" if self.watch.has_issue else "Model files")

    def finish_close(self):
        if (
            self.closing
            and self.worker is None
            and not self.watch.busy
            and not self.protection.busy
        ):
            C.QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        self.closing = True
        self.notices.toggle(False)
        self.comparison.close()
        self.watch.stop()
        self.protection.stop()
        if self.worker is not None or self.watch.busy or self.protection.busy:
            event.ignore()
            if self.worker is not None:
                self.stop()
        else:
            event.accept()

    def note(self, stamp, msg):
        source, action, detail = "System", "Monitor", msg
        if msg.startswith("DEFENDER "):
            eid, detail = msg[9:].split("  ", 1)
            source, action = "Defender", f"Event {eid}"
            self.def_alerts.appendleft((stamp, eid, detail))
            self.notices.send(
                "defender" + eid,
                "Microsoft Defender event " + eid,
                "Review the event in Windows Security.",
            )
            self.refresh_alerts()
        elif msg.startswith("MSI 11707  "):
            source, action, detail = "MSI", "Installed", msg.split("  ", 1)[1]
        elif msg.startswith("AUDIT 4663  "):
            source, action, detail = "Audit", "Access used", msg.split("  ", 1)[1]
        elif msg.startswith("ML READY  "):
            source, action, detail = "ML", "Baseline ready", msg.split("  ", 1)[1]
        elif "unavailable" in msg or "stream stopped" in msg:
            action = "Source offline"
        self.log_line(stamp, source, action, detail)
        self.refresh_feed()

    @C.Slot(str, object)
    def receive_live(self, kind, value):
        """Keep events and history in order. Repaint only once per burst."""
        if self.closing:
            return
        if kind in ("error", "profile_ready", "ready"):
            self.flush_updates()
            self.receive(kind, value)
            return
        self._batch = True
        try:
            if kind == "performance":
                self._recent["performance"] = value
            else:
                self.receive(kind, value)
        finally:
            self._batch = False
        if not self._flush.isActive():
            self._flush.start(16)

    def flush_updates(self):
        self._flush.stop()
        dirty, latest = self._dirty, self._recent
        self._dirty, self._recent = set(), {}
        if self.closing:
            return
        if "performance" in latest:
            self.receive("performance", latest["performance"])
        if "baseline" in latest:
            self.show_baseline(*latest["baseline"])
        if "alerts" in dirty:
            self.refresh_alerts()
        if "feed" in dirty:
            self.refresh_feed()
        if "history" in dirty:
            self.refresh_history()
        if "processes" in dirty and self.pages.currentIndex() == 1:
            self.refresh_processes()

    @C.Slot(str, object)
    def receive(self, kind, value):
        if self.closing:
            return
        if kind == "error":
            self.failed = True
            self.show_log_state()
            self.problem.setText(
                f"Collection stopped. {value}  Use Retry or choose another folder."
            )
            self.problem.show()
            return
        if kind == "notice":
            self.note(*value)
        elif kind in ("profile_ready", "profile"):
            value, rows = value if kind == "profile_ready" else (value, None)
            if self.review_book and self.review_book.key != value.key:
                self.cases.clear()
            self.review_book = value
            self.load_reviews(rows)
        elif kind == "growth":
            self.growth = value
        elif kind == "ready":
            self.history, n, ready, self.channels, sources, file_count, self.process_list = value
            self.started = True
            if not self.stopping:
                self.watch.set_active(True)
                self.status.setText("●  Live")
            self.show_baseline(n, "BASELINE READY" if ready else "")
            self.refresh_alerts()
            self.refresh_history()
            if self.pages.currentIndex() == 1:
                self.refresh_processes()
            self.log_line(
                clock(), "System", "Monitoring", f"{file_count} direct files in {self.folder.name}"
            )
            self.log_line(
                clock(),
                "ML",
                "Model ready" if ready else "Learning",
                "Saved baseline loaded" if ready else f"{n} of {BASELINE} intervals collected",
            )
            for source in OPTIONAL:
                if source not in sources:
                    self.log_line(
                        clock(),
                        "System",
                        "Source offline",
                        source.title() + " totals unavailable for the ML history",
                    )
            self.refresh_feed()
        elif kind == "resources":
            self.guide.activity(value)
        elif kind == "days":
            self.guide.days = value
            if self.guide.isVisible() and self.guide.section.currentIndex() == 2:
                self.guide.populate()
        elif kind == "performance":
            stamp, snapshot = value
            self.last.setText(f"{stamp}   /   {snapshot.elapsed:.1f} s")
            self.comparison.update_values(stamp, snapshot)
            disk = snapshot.disks.get(self.comparison.keys[2][0])
            self.guide.values = dict(
                cpu=snapshot.utility
                if self.comparison.cpu.currentData() == "utility" and snapshot.utility is not None
                else snapshot.cpu,
                ram=snapshot.memory,
                disk=disk.active if disk else None,
            )
            if self.guide.isVisible():
                self.guide.update_answer()
        elif kind == "tick":
            if value.get("rewrites", 0) >= 40:
                self.security_event(
                    "File burst",
                    f"{value['rewrites']} files changed or disappeared in about one second. Check backups and sync. This alone cannot confirm ransomware.",
                )
            if value.get("starts", 0) >= 12:
                self.security_event(
                    "App burst",
                    f"{value['starts']} processes started in about one second. Review recent activity for installations and updates.",
                )
            self.process_list = value["processes"]
            self.change_count += value["changes"]
            if self.channels != value["channels"]:
                self.channels = value["channels"]
                self.show_log_state()
            if not self.stopping and self.protection.auto.isChecked():
                self.protection.enqueue(self.folder, value.get("installers", ()))
            for data in reversed(value["events"]):
                self.log_line(value["stamp"], *data)
            self.refresh_feed()
            if self.pages.currentIndex() == 1:
                self.refresh_processes()
        elif kind == "skipped":
            self.nearby.clear()
        elif kind == "summary":
            entry, n, detail, *timing = value
            stamp, values, state, score = entry
            self.history = ([entry] + self.history)[:200]
            self.show_baseline(n, state, score)
            self.refresh_history()
            if state == "REVIEW":
                case = Case(stamp, score, detail, values, list(self.nearby))
                group, fresh = add_case(self.cases, case, timing[0] if timing else time.monotonic())
                if priority(group.score) == "High":
                    self.notices.send(
                        "ML",
                        "Unusual activity",
                        "Open Alerts to review this interval. Busy workloads can also trigger it.",
                    )
                if fresh:
                    self.log_line(clock(), "ML", f"{priority(group.score)} at start", detail)
                self.refresh_alerts()
                self.refresh_feed()
            self.nearby.clear()
