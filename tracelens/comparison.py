"""Display device-specific, unsmoothed measurements and a short comparison table."""

import os
from collections import deque
from statistics import fmean

from .performance import default_adapter, default_disk
from .ui import BLUE, INK, MUTED, TEAL, Choice, W, button, label, layout, line, table


def rate_text(value, bits=False):
    if value is None:
        return "—"
    units = ("bps", "Kbps", "Mbps", "Gbps") if bits else ("B/s", "KB/s", "MB/s", "GB/s")
    for unit in units:
        if value < 1000 or unit == units[-1]:
            if 0 < value < 1:
                return f"{value:.3g} {unit}"
            return f"{value:.1f} {unit}" if unit != units[0] and value else f"{value:.0f} {unit}"
        value /= 1000


def pct(value):
    if value is None:
        return "—"
    if 0 < value < 1:
        return "<0.1%" if value < 0.1 else f"{value:.1f}%"
    return f"{int(value + 0.5)}%"


def update_choices(widget, options, automatic):
    selected = widget.currentData()
    entries = [(f"Auto · {automatic}" if automatic else "Auto · unavailable", None)]
    entries.extend((k, k) for k in sorted(options))
    if selected and selected not in options:
        entries.append((f"{selected} · unavailable", selected))
    existing = [(widget.itemText(i), widget.itemData(i)) for i in range(widget.count())]
    if entries != existing:
        widget.blockSignals(True)
        widget.clear()
        for title, key in entries:
            widget.addItem(title, key)
        widget.setCurrentIndex(max(0, widget.findData(selected)) if selected else 0)
        widget.blockSignals(False)
    return selected or automatic


def summary_rows(history):
    labels = (
        "CPU (%)",
        "Memory (%)",
        "Disk active (%)",
        "Disk read",
        "Disk write",
        "Network receive",
        "Network send",
    )
    rows = []
    for index, (label_text, column) in enumerate(zip(labels, zip(*history))):
        valid = [v for v in column if v is not None]
        values = (column[-1], fmean(valid), min(valid), max(valid)) if valid else [None] * 4
        if index < 3:
            rendered = [
                (f"{x:.3g}" if 0 < x < 0.01 else f"{x:.2f}") if x is not None else "—"
                for x in values
            ]
        else:
            rendered = [rate_text(x, bits=index >= 5) for x in values]
        rows.append((label_text, *rendered, str(len(valid))))
    return rows


class Comparison(W.QDialog):
    """One set of selectors drives the overview and comparison window together."""

    def __init__(self, parent, metrics):
        super().__init__(parent)
        self.setWindowTitle("TraceLens  •  Compare readings")
        self.setObjectName("Root")
        self.setMinimumSize(730, 564)
        self.resize(780, 594)
        self.metrics = metrics
        self.records = deque(maxlen=30)
        self.last = None
        self.keys = None
        box = layout(self, margin=21, gap=11)
        row = line(box)
        row.addWidget(label("Compare readings", 21, INK, 700))
        row.addStretch()
        self.fresh = label("Waiting for data", 12, TEAL, 600)
        row.addWidget(self.fresh)
        box.addWidget(
            label(
                "Open Task Manager → Performance. Choose the same disk and adapter here. "
                "Each app samples independently, so compare several updates.",
                13,
                MUTED,
                400,
                True,
            )
        )
        row = line(box, 12)
        self.cpu, self.disk, self.nic = Choice(), Choice(), Choice()
        self.cpu.addItem("Processor time", "time")
        if os.name == "nt":
            self.cpu.addItem("Processor utility", "utility")
        for name, choice in (
            ("CPU measure", self.cpu),
            ("Physical disk", self.disk),
            ("Network adapter", self.nic),
        ):
            col = W.QVBoxLayout()
            col.setSpacing(5)
            col.addWidget(label(name, 12, INK, 600))
            choice.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed)
            choice.setMinimumWidth(160)
            if not choice.count():
                choice.addItem("Auto · waiting", None)
            choice.currentIndexChanged.connect(self.redraw)
            col.addWidget(choice)
            row.addLayout(col, 1)
        self.data = table(
            ["Reading", "Now", "Mean", "Low", "High", "Valid"],
            [0, 110, 110, 110, 110, 62],
            lambda _r, c: TEAL if c == 1 else BLUE if c == 2 else None,
        )
        self.data.setMinimumHeight(280)
        box.addWidget(self.data, 1)
        self.note = label(
            "The most recent 30 readings stay in memory during this session.", 12, MUTED, 400, True
        )
        box.addWidget(self.note)
        self.app_usage = label("TraceLens app + monitor   /   Waiting for data", 12, TEAL, 600)
        self.app_usage.setToolTip(
            "Dashboard and monitoring processes. Total CPU share and summed resident memory. Shared pages can count twice."
        )
        box.addWidget(self.app_usage)
        row = line(box)
        self.source = label("", 12, INK, 600, True)
        row.addWidget(self.source, 1)
        row.addWidget(button("Reset stats", self.clear_stats))
        row.addWidget(button("Done", self.hide, "Primary"))

    def showEvent(self, event):
        self.data.model().put(summary_rows(self.records))
        super().showEvent(event)

    def clear_stats(self):
        self.records.clear()
        self.data.model().put([])
        self.note.setText("Waiting for new samples. The live graphs and ML history are unchanged.")

    def reset(self):
        self.last = self.keys = None
        self.fresh.setText("Waiting for data")
        self.source.clear()
        self.app_usage.setText("TraceLens app + monitor   /   Waiting for data")
        self.clear_stats()

    def redraw(self, *_):
        if self.last:
            self.update_values(*self.last, change=True)

    def update_values(self, stamp, s, change=False):
        self.last = (stamp, s)
        disk_key = update_choices(self.disk, s.disks, default_disk(s.disks))
        adapter_key = update_choices(self.nic, s.adapters, default_adapter(s.adapters))
        utility = self.cpu.currentData() == "utility"
        fallback = utility and s.utility is None
        utility = utility and not fallback
        use = s.utility if utility else s.cpu
        source = "Windows processor utility" if utility else s.source
        d = s.disks.get(disk_key)
        net = s.adapters.get(adapter_key)
        active, read, write = (d.active, d.read, d.write) if d else (None, None, None)
        rx, tx = (net.receive, net.send) if net else (None, None)
        io_sum = read + write if read is not None and write is not None else None
        disk_pct = active is not None
        disk_mode = (
            "active"
            if disk_pct
            else (
                "both"
                if io_sum is not None
                else "read"
                if read is not None
                else "write"
                if write is not None
                else "pending"
            )
        )
        keys = (source, "ram", (disk_key, disk_mode), adapter_key)
        if change and self.keys == keys:
            # A requested utility metric can fall back to the same time source.
            # Explain the fallback even though there is no new measurement.
            self.source.setText(
                "Utility unavailable. Using " + source if fallback else "CPU source    " + source
            )
            return
        if self.keys != keys or s.elapsed >= 5.0:
            self.records.clear()
        self.records.append((use, s.memory, active, read, write, rx, tx))
        self.fresh.setText(f"{stamp}    /    {s.elapsed:.2f} s interval")
        detail = "Utility unavailable. Using " + source if fallback else "CPU source    " + source
        self.source.setText(detail)
        self.note.setText(
            f"Showing {len(self.records)} of 30 samples. The Valid column counts readings used for each mean. "
            "Rate units scale automatically. Zero means idle, and — means unavailable."
        )
        cpu_text = f"{s.app_cpu:.2f}%" if s.app_cpu is not None else "—"
        mem_text = f"{s.app_rss / 2**20:.1f} MiB" if s.app_rss is not None else "—"
        self.app_usage.setText(
            f"TraceLens app + monitor    /    CPU {cpu_text}    /    Memory {mem_text}"
        )
        if self.isVisible() or self.parent() is None:
            self.data.model().put(summary_rows(self.records))

        # Changing a selection must not insert a duplicate point into an unchanged graph.
        def plot(i, heading, unit, point, text, caption):
            widget = self.metrics[i]
            if not self.keys or self.keys[i] != keys[i]:
                widget.graph.values.clear()
            elif change:
                return
            widget.title.setText(heading if len(heading) <= 15 else heading[:13] + "…")
            widget.title.setToolTip(heading)
            widget.unit.setText(unit)
            widget.graph.percent = i < 2 or (i == 2 and disk_pct)
            widget.put(point, text, caption)

        gap = not 0.5 <= s.elapsed < 5.0
        cpu_note = source if use is not None else "Waiting for CPU counters"
        if gap:
            cpu_note = "Resampling after a pause"
        plot(0, "CPU", "Utility" if utility else "Time", use, pct(use), cpu_note)
        plot(
            1,
            "Memory",
            "In use",
            s.memory,
            pct(s.memory),
            f"{s.used / 2**30:.2f} / {s.total / 2**30:.2f} GiB used",
        )
        disk_label = disk_key or "Disk"
        if "disk" not in disk_label.casefold():
            disk_label = "Disk " + disk_label
        if disk_pct:
            plot(
                2,
                disk_label,
                "Active time",
                active,
                pct(active),
                f"R {rate_text(read)}   W {rate_text(write)}",
            )
        else:
            rate = io_sum
            unit = "I/O rate"
            if rate is None and read is not None:
                unit, rate = "Read", read
            elif rate is None and write is not None:
                unit, rate = "Write", write
            if rate is not None:
                note = f"R {rate_text(read)}   W {rate_text(write)}"
            elif not d:
                note = "No disk counter available"
            elif gap:
                note = "Resampling after a pause"
            else:
                note = "Waiting for disk counters"
            plot(2, disk_label, unit, rate, rate_text(rate), note)
        network_note = f"Send   {rate_text(tx, True)}"
        if not net:
            network_note = "Adapter unavailable"
        elif net.up is False:
            network_note = "Offline  ·  " + network_note
        elif gap:
            network_note = "Resampling after a pause"
        elif rx is None and tx is None:
            network_note = "Waiting for network data"
        net_label = adapter_key or "Network"
        if not any(
            word in net_label.casefold()
            for word in ("wi-fi", "wifi", "ethernet", "wlan", "network", "adapters")
        ):
            net_label = "Net " + net_label
        plot(3, net_label, "Receive", rx, rate_text(rx, True), network_note)
        self.keys = keys
