"""Reusable Qt widgets, tables and color palette."""

import os
from collections import deque
from datetime import datetime

from PySide6 import QtCore as C
from PySide6 import QtGui as G
from PySide6 import QtWidgets as W

INK = "#132f44"
MUTED = "#526a7c"
TEAL = "#007969"
BLUE = "#3068ca"
VIOLET = "#7250bb"
ORANGE = "#ae550f"
RED = "#b12e43"
LINE = "#d9e3e8"
BG = "#f1f5f7"
FONT = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
Qt = C.Qt
STYLE = """
QWidget { color:#132f44; font-size:13px; }
QWidget#Root, QStackedWidget, QScrollArea {background:#f1f5f7; border:0;}
QFrame#Header {background:#102e41; border:0;}
QFrame#Card {background:white; border:1px solid #d9e3e8; border-radius:13px;}
QFrame#Foot {background:white; border-top:1px solid #d9e3e8;}
QLabel {background:transparent; border:none;}
QPushButton {background:#ffffff; color:#24445a; border:1px solid #c8d6dc;
  padding:8px 14px; border-radius:7px; font-weight:600;}
QPushButton:hover {background:#e7f6f2; color:#006b5e; border-color:#89cabb;}
QPushButton:pressed {background:#d2eee9;}
QPushButton:disabled {background:#ebf0f3; color:#697e8c;}
QPushButton:focus {border:1px solid #259d8c;}
QPushButton#Primary {background:#99ebd6; padding:8px 15px; color:#123b41; border:0;}
QPushButton#Primary:hover {background:#c2fff1;}
QPushButton#Nav {background:transparent; color:#cedde5; border:0; padding:9px 6px;}
QPushButton#Nav:checked {background:#285063; color:#ffffff;}
QPushButton#Nav:hover {background:#22465a;}
QPushButton#Link {color:#006f63; border:0; background:transparent; padding:6px 3px;}
QPushButton#Link:hover {color:#005448; text-decoration:underline;}
QLineEdit, QComboBox {background:white; border:1px solid #cbd9df; border-radius:6px; padding:7px 10px;}
QLineEdit:focus, QComboBox:focus {border:1px solid #379989;}
QComboBox::drop-down {border:none; width:22px;}
QComboBox QAbstractItemView {background:#ffffff; color:#173346; selection-background-color:#def2ed; selection-color:#00685f;}
QTableView {background:white; alternate-background-color:#f8fbfc; border:0; outline:0; color:#234052;
    selection-background-color:#d8f2ed; selection-color:#15544e;}
QTableView::item {border-bottom:1px solid #edf1f3; padding:0px 6px;}
QTableView::item:hover {background:#edf7f6;}
QHeaderView::section {background:#f2f6f8; color:#4c6678; font-size:12px; font-weight:600;
    padding:7px 6px; border:0; border-bottom:1px solid #d9e3e8;}
QHeaderView, QTableCornerButton::section { background:#f2f6f8; border:0; }
QScrollBar:vertical {border:0;background:#f3f6f8; width:10px; margin:0;}
QScrollBar::handle:vertical {background:#b9cbd4; border-radius:4px; min-height:22px;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:none;}
QProgressBar {background:#e5edef; border:0; border-radius:4px; height:8px; max-height:8px;}
QProgressBar::chunk {background:#0c9782; border-radius:4px;}
QToolTip {color:#fff;background:#173347; border:1px solid #365568; padding:6px;}
"""


def layout(container, vertical=True, margin=0, gap=0):
    box = W.QVBoxLayout(container) if vertical else W.QHBoxLayout(container)
    box.setContentsMargins(margin, margin, margin, margin)
    box.setSpacing(gap)
    return box


def line(parent, gap=10):
    bar = W.QHBoxLayout()
    bar.setSpacing(gap)
    parent.addLayout(bar)
    return bar


DARK_COLORS = {
    INK: "#e7f1fa",
    MUTED: "#acc5d7",
    TEAL: "#83e6cf",
    BLUE: "#88bcff",
    ORANGE: "#ffc17b",
    VIOLET: "#bdaaff",
    RED: "#ff9a96",
}


def display_color(color):
    app = W.QApplication.instance()
    return DARK_COLORS.get(color, color) if app and app.property("night") else color


def theme(night):
    app = W.QApplication.instance()
    app.setProperty("night", night)
    style = STYLE
    if night:
        for old, new in {
            **DARK_COLORS,
            "#f1f5f7": "#0c1c2b",
            "background:white": "background:#142c3e",
            "background:#ffffff": "background:#193749",
            "#24445a": "#deebfa",
            "#234052": "#dbebf6",
            "#d9e3e8": "#294457",
            "#cbd9df": "#345466",
            "#c8d6dc": "#416074",
            "#f8fbfc": "#183246",
            "#f2f6f8": "#1e4054",
            "#4c6678": "#a8c5d3",
            "#e8eff3": "#284960",
            "#edf1f3": "#29475c",
            "#e7f6f2": "#295069",
            "#006b5e": "#a8f9df",
            "#edf7f6": "#204b62",
            "#f3f6f8": "#102c3e",
            "#006f63": "#86ead4",
            "#d8f2ed": "#285468",
            "#15544e": "#efffff",
            "#173346": "#d8ecff",
        }.items():
            style = style.replace(old, new)
        style += "QMenu,QMessageBox,QDialog,QComboBox QAbstractItemView{background:#152e42;color:#edf5ff;} QToolTip {background:#132f44;color:white;}"
    app.setStyleSheet(style)
    for w in app.allWidgets():
        if isinstance(w, W.QLabel) and hasattr(w, "tl_style") and not getattr(w, "badge", False):
            color, rest = w.tl_style
            w.setStyleSheet(f"color:{display_color(color)};" + rest)


def label(text, size=13, color=INK, weight=400, wrap=False):
    w = W.QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(wrap)
    rest = f"font-size:{size}px; font-weight:{weight};"
    w.tl_style = (color, rest)
    w.setStyleSheet(f"color:{display_color(color)};" + rest)
    return w


def button(text, action, kind=""):
    w = W.QPushButton(text)
    if kind:
        w.setObjectName(kind)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(action)
    return w


def card(margin=17, gap=9):
    area = W.QFrame()
    area.setObjectName("Card")
    return area, layout(area, margin=margin, gap=gap)


def tone(widget, color, background):
    widget.badge = True
    style = (
        f"color:{color};background:{background};font-size:12px;"
        "font-weight:600;padding:5px 10px;border-radius:6px;"
    )
    if widget.styleSheet() != style:
        widget.setStyleSheet(style)


def stamp_text(timestamp):
    try:
        return datetime.fromtimestamp(timestamp).strftime("%d %b  %H:%M:%S") if timestamp else "—"
    except (OverflowError, OSError, ValueError):
        return "—"


def icon():
    pixmap = G.QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = G.QPainter(pixmap)
    p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(G.QColor("#93ead5"))
    p.drawRoundedRect(C.QRectF(0, 0, 64, 64), 15, 15)
    p.setPen(
        G.QPen(
            G.QColor(INK),
            4.3,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    p.drawPolyline(
        G.QPolygonF(
            [
                C.QPointF(x, y)
                for x, y in [(10, 34), (20, 34), (28, 15), (36, 49), (43, 34), (54, 34)]
            ]
        )
    )
    p.end()
    return G.QIcon(pixmap)


class Choice(W.QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.setPen(
            G.QPen(
                G.QColor(MUTED),
                1.5,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        x, y = self.width() - 13, self.height() * 0.5
        painter.drawPolyline(
            G.QPolygonF([C.QPointF(x - 4, y - 2), C.QPointF(x, y + 2), C.QPointF(x + 4, y - 2)])
        )
        painter.end()


class Spark(W.QWidget):
    """One real point per second. Blank historical space has no invented data."""

    def __init__(self, color, percent):
        super().__init__()
        self.color, self.percent = G.QColor(color), percent
        self.values = deque(maxlen=300)
        self.span = 60
        self.setFixedHeight(55)
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)

    def append(self, value):
        self.values.append(value)
        self.update()

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        w, h = self.width() - 10, self.height() - 10
        data = list(self.values)[-self.span :]
        actual = [v for v in data if v is not None]
        p.setPen(G.QPen(G.QColor("#e6edf1"), 1, Qt.PenStyle.DashLine))
        for i in range(3):
            p.drawLine(C.QPointF(5, 5 + i * h * 0.5), C.QPointF(w + 5, 5 + i * h * 0.5))
        if actual:
            ceiling = 100.0 if self.percent else max(1, max(actual) * 1.1)
            gradient = G.QLinearGradient(0, 0, 0, self.height())
            shade = G.QColor(self.color)
            shade.setAlpha(64)
            gradient.setColorAt(0, shade)
            shade.setAlpha(9)
            gradient.setColorAt(1, shade)
            path = G.QPainterPath()
            first = last = None
            for i, v in enumerate(data + [None]):
                if v is None:
                    if first is not None:
                        area = G.QPainterPath(path)
                        area.lineTo(last.x(), h + 6)
                        area.lineTo(first.x(), h + 6)
                        area.closeSubpath()
                        p.fillPath(area, gradient)
                        p.setPen(
                            G.QPen(
                                self.color,
                                2.1,
                                Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin,
                            )
                        )
                        p.drawPath(path)
                        p.setBrush(self.color)
                        p.setPen(Qt.PenStyle.NoPen)
                        p.drawEllipse(last, 3.2, 3.2)
                        path, first = G.QPainterPath(), None
                    continue
                x = 5 + w * (self.span - len(data) + i) / (self.span - 1)
                last = C.QPointF(x, 5 + h * (1 - min(1, max(0, v / ceiling))))
                if first is None:
                    first = last
                    path.moveTo(last)
                else:
                    path.lineTo(last)
        p.end()


class Metric(W.QFrame):
    def __init__(self, title, color, percent):
        super().__init__()
        self.setObjectName("Card")
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        stack = layout(self, margin=12, gap=3)
        row = line(stack)
        self.title = label(title, 13, MUTED, 600)
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        row.addWidget(self.title, 1)
        self.unit = label("0–100%" if percent else "Total rate", 11, color, 600)
        row.addWidget(self.unit)
        self.value = label("—", 22, INK, 700)
        stack.addWidget(self.value)
        self.graph = Spark(color, percent)
        stack.addWidget(self.graph)
        self.caption = label("Waiting for the first sample", 11, MUTED)
        self.caption.setMinimumWidth(0)
        self.caption.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        stack.addWidget(self.caption)

    def put(self, number, text, caption):
        self.value.setText(text)
        self.caption.setText(caption)
        self.caption.setToolTip(caption)
        self.graph.append(number)


class Rows(C.QAbstractTableModel):
    """Cells are read-only. Formatters keep labels separate from sortable values."""

    def __init__(self, headings, styling, parent):
        super().__init__(parent)
        self.headings, self.rows, self.styling = headings, [], styling

    def rowCount(self, parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=C.QModelIndex()):
        return len(self.headings)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row, col = self.rows[index.row()], index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return row[col]
        if role == Qt.ItemDataRole.ToolTipRole:
            import html

            return "<qt>" + html.escape(str(row[col])) + "</qt>"
        if role == Qt.ItemDataRole.ForegroundRole and self.styling:
            color = self.styling(row, col)
            if color:
                return G.QColor(display_color(color))
        return None

    def headerData(self, section, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headings[section]
        return None

    def put(self, rows):
        if self.rows == rows:
            return
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


def table(headings, widths, styling=None):
    view = W.QTableView()
    model = Rows(headings, styling, view)
    view.setModel(model)
    view.setAlternatingRowColors(True)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(35)
    view.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
    view.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
    view.setVerticalScrollMode(W.QAbstractItemView.ScrollMode.ScrollPerPixel)
    view.setWordWrap(False)
    view.setShowGrid(False)
    h = view.horizontalHeader()
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    h.setHighlightSections(False)
    for i, width in enumerate(widths):
        if width:
            view.setColumnWidth(i, width)
        else:
            h.setSectionResizeMode(i, W.QHeaderView.ResizeMode.Stretch)
    return view


def event_color(row, col):
    if col == 0:
        return MUTED
    if col == 1:
        return {
            "Model": RED,
            "Installer": VIOLET,
            "File": TEAL,
            "App": BLUE,
            "ML": ORANGE,
            "Defender": RED,
            "System": MUTED,
            "Audit": VIOLET,
            "MSI": VIOLET,
        }.get(row[1])
