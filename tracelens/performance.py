"""One-second display readings. The ML collector retains its system-wide features."""

import math
import os
import re
import time
from dataclasses import dataclass

import psutil

from . import pdh

ERRORS = (OSError, psutil.Error, RuntimeError, NotImplementedError, AttributeError)


@dataclass(frozen=True)
class Disk:
    active: float | None  # percent of time busy
    read: float | None  # bytes per second
    write: float | None


@dataclass(frozen=True)
class Adapter:
    receive: float | None  # bits per second
    send: float | None
    up: bool | None


@dataclass(frozen=True)
class Snapshot:
    elapsed: float
    cpu: float | None
    source: str
    utility: float | None
    used: int
    total: int
    disks: dict[str, Disk]
    adapters: dict[str, Adapter]
    app_cpu: float | None = None
    app_rss: int | None = None

    @property
    def memory(self):
        return 100 * self.used / self.total if self.total else None


def percent(value):
    if value is None or not math.isfinite(value):
        return None
    return min(100.0, max(0.0, value))


def rate(previous, current, field, elapsed):
    a, b = getattr(previous, field, None), getattr(current, field, None)
    if a is None or b is None or b < a or elapsed <= 0:
        return None
    return (b - a) / elapsed


def network_rates(before, after, elapsed, stats):
    data = {}
    for name, new in after.items():
        old = before.get(name)
        rx = rate(old, new, "bytes_recv", elapsed)
        tx = rate(old, new, "bytes_sent", elapsed)
        data[name] = Adapter(
            None if rx is None else rx * 8,
            None if tx is None else tx * 8,
            getattr(stats.get(name), "isup", None),
        )
    return data


def default_adapter(adapters):
    """Prefer up Wi-Fi interfaces. A manually selected adapter always wins."""

    def rank(name):
        key = name.casefold()
        wlan = bool(re.search(r"wi[-_ \u2010-\u2015]?fi|wireless|wlan|^wl[a-z0-9]", key))
        virtual = key == "lo" or any(
            s in key
            for s in (
                "loopback",
                "virtual",
                "vethernet",
                "docker",
                "vpn",
                "wi-fi direct",
                "vbox",
                "vmware",
                "tunnel",
            )
        )
        state = adapters[name].up
        empty = adapters[name].receive is None and adapters[name].send is None
        return (state is False, virtual, empty, not wlan, state is None, key)

    return min(adapters, key=rank, default=None)


def disk_name(name):
    match = re.fullmatch(r"PhysicalDrive(\d+)", name, flags=re.I)
    return f"Disk {int(match[1])}" if match else name


def disk_rates(before, after, elapsed, native):
    # Index by physical drive number so changing drive letters cannot combine disks.
    result = {}
    for raw, current in after.items():
        old = before.get(raw)
        busy = rate(old, current, "busy_time", elapsed)  # ms per second on Linux
        result[disk_name(raw)] = Disk(
            percent(busy / 10) if busy is not None else None,
            rate(old, current, "read_bytes", elapsed),
            rate(old, current, "write_bytes", elapsed),
        )
    fields = [native.get(k, {}) for k in ("idle", "read", "write")]
    for instance in set().union(*fields):
        match = re.match(r"^(\d+)(?:\s|$)", instance)
        if not match:
            continue
        name = f"Disk {int(match[1])}"
        fallback = result.get(name, Disk(None, None, None))
        idle, read, write = (v.get(instance) for v in fields)
        result[name] = Disk(
            percent(100 - idle) if idle is not None else fallback.active,
            read if read is not None else fallback.read,
            write if write is not None else fallback.write,
        )
    return result


def default_disk(disks):
    def rank(name):
        number = re.fullmatch(r"Disk (\d+)", name)
        disk = disks[name]
        return (
            disk.active is None and disk.read is None and disk.write is None,
            not bool(number),
            int(number[1]) if number else 0,
            name.startswith(("loop", "ram", "dm-")),
            name,
        )

    return min(disks, key=rank, default=None)


def available(fn, **kwargs):
    try:
        return fn(**kwargs) or {}
    except ERRORS:
        return {}


def devices(fn, flag, total_name):
    """Use a clearly named aggregate only when the per-device API returns nothing."""
    found = available(fn, **{flag: True}, nowrap=False)
    if found:
        return found
    combined = available(fn, **{flag: False}, nowrap=False)
    return {total_name: combined} if combined else {}


def native_adapters(data):
    # These Windows rates are already normalized to bytes per second.
    rx, tx = data.get("receive", {}), data.get("send", {})
    result = {}
    for name in sorted(rx.keys() | tx.keys()):
        if name.casefold() == "_total":
            continue
        down, up = rx.get(name), tx.get(name)
        if down is not None or up is not None:
            result[name] = Adapter(
                down * 8 if down is not None else None,
                up * 8 if up is not None else None,
                None,
            )
    return result


def next_deadline(deadline, measured):
    """Use a fixed cadence. Never force a tiny catch-up sample after a delayed tick."""
    return deadline + 1.0 if measured - deadline <= 0.20 else measured + 1.0


class Sampler:
    def __init__(self, notify):
        self.notify = notify
        self.native = None
        self.process = None
        try:
            own = psutil.Process()
            own.cpu_percent(None)
            self.process = own
        except ERRORS:
            pass
        self.cores = psutil.cpu_count() or 1
        if os.name == "nt":
            try:
                self.native = pdh.Query()
            except ERRORS:
                notify("Windows performance counters unavailable. Using system snapshots.")
        self.stats = available(psutil.net_if_stats)
        self.disks, self.nics = self.counters()
        self.at = time.monotonic()
        self.stats_due = self.at + 5

    @staticmethod
    def counters():
        return (
            devices(psutil.disk_io_counters, "perdisk", "All disks"),
            devices(psutil.net_io_counters, "pernic", "All adapters"),
        )

    def read(self, cpu, ram):
        data = {}
        if self.native:
            try:
                data = self.native.sample()
            except ERRORS:
                self.close()
                self.notify("Windows performance counters unavailable. Using system snapshots.")
        disks, nics = self.counters()
        now = time.monotonic()
        elapsed = now - self.at
        if now >= self.stats_due or nics.keys() != self.nics.keys():
            self.stats = available(psutil.net_if_stats)
            self.stats_due = now + 5
        # Short delays still have a real rate. Divide by actual time and expose it
        # in the UI. Long gaps after sleep restart the device baselines.
        valid = 0.5 <= elapsed < 5.0
        if not valid:
            # A suspend or clock gap must never produce a spike or a stale short-term rate.
            data = {}
        disk_values = disk_rates(self.disks if valid else {}, disks, elapsed, data)
        net_values = network_rates(self.nics if valid else {}, nics, elapsed, self.stats)
        if not net_values or "All adapters" in net_values:
            net_values = native_adapters(data) or net_values
        self.disks, self.nics, self.at = disks, nics, now
        native_cpu = percent(data.get("time"))
        source = "Windows processor time" if native_cpu is not None else "psutil CPU time"
        chosen = native_cpu if native_cpu is not None else cpu
        app_cpu = app_rss = None
        if self.process is not None:
            try:
                used = self.process.cpu_percent(None)
                app_cpu = percent(used / self.cores) if valid else None
                app_rss = self.process.memory_info().rss
            except ERRORS:
                pass
        return Snapshot(
            elapsed,
            percent(chosen) if valid else None,
            source,
            percent(data.get("utility")),
            ram.total - ram.available,
            ram.total,
            disk_values,
            net_values,
            app_cpu,
            app_rss,
        )

    def close(self):
        if self.native:
            self.native.close()
            self.native = None
