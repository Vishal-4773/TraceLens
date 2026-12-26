"""Separate the monitor's Python runtime from Qt's input and paint loop."""

import multiprocessing as mp
import os
import threading
import time
from dataclasses import replace

import psutil
from PySide6 import QtCore as C

from .monitor import Collector, safe


def _collect(folder, profile, audit, target, flags, parent_pid):
    # Only the worker and its parent hold the endpoints of this private pipe.
    worker = Collector(folder, profile, audit)
    worker.cancel, worker.details, worker.freeze, worker.reload_reviews = flags
    lock = threading.Lock()
    parent = None
    try:
        parent = psutil.Process(parent_pid)
        parent.cpu_percent(None)
    except psutil.Error:
        parent = None

    def send(kind, value):
        if kind == "performance" and parent is not None:
            stamp, sample = value
            try:
                cpu = parent.cpu_percent(None) / (psutil.cpu_count() or 1)
                rss = parent.memory_info().rss
                value = (
                    stamp,
                    replace(
                        sample,
                        app_cpu=None
                        if sample.app_cpu is None
                        else min(100.0, sample.app_cpu + cpu),
                        app_rss=None if sample.app_rss is None else sample.app_rss + rss,
                    ),
                )
            except psutil.Error:
                value = (stamp, replace(sample, app_cpu=None, app_rss=None))
        if kind == "performance" and parent is None:
            value = (value[0], replace(value[1], app_cpu=None, app_rss=None))
        try:
            with lock:
                target.send((kind, value))
        except (BrokenPipeError, EOFError, OSError):
            worker.cancel.set()

    worker.packet.connect(send, C.Qt.ConnectionType.DirectConnection)
    try:
        worker.run()
    finally:
        target.close()


class MonitorBridge(C.QThread):
    """The GUI only sets local flags. Process creation, pipe reads and joins stay here."""

    packet = C.Signal(str, object)

    def __init__(self, folder, profile, audit):
        super().__init__()
        self.options = (folder, profile, audit)
        self.cancel = threading.Event()
        self.details = threading.Event()
        self.freeze = threading.Event()
        self.reload_reviews = threading.Event()

    def run(self):
        context = mp.get_context("spawn")
        rx = tx = child = None
        error_sent = False
        try:
            if self.cancel.is_set():
                return
            flags = [context.Event() for _ in range(4)]
            stop, details, freeze, reviews = flags
            rx, tx = context.Pipe(duplex=False)
            child = context.Process(
                target=_collect,
                args=(*self.options, tx, flags, os.getpid()),
                daemon=True,
                name="TraceLens monitor",
            )
            if self.details.is_set():
                details.set()
            if self.freeze.is_set():
                freeze.set()
            child.start()
            tx.close()
            stopping = None
            while True:
                if self.cancel.is_set():
                    if stopping is None:
                        stopping = time.monotonic()
                        stop.set()
                    if time.monotonic() - stopping > 8:
                        break
                for local, remote in ((self.details, details), (self.freeze, freeze)):
                    if local.is_set() != remote.is_set():
                        remote.set() if local.is_set() else remote.clear()
                if self.reload_reviews.is_set():
                    self.reload_reviews.clear()
                    reviews.set()
                if rx.poll(0.08):
                    try:
                        kind, value = rx.recv()
                    except EOFError:
                        break
                    if kind == "error":
                        error_sent = True
                    self.packet.emit(kind, value)
                elif not child.is_alive():
                    break
            if not self.cancel.is_set() and not error_sent:
                self.packet.emit("error", "Background monitor stopped unexpectedly.")
        except Exception as exc:
            if not self.cancel.is_set():
                self.packet.emit("error", "Background monitor unavailable. " + safe(str(exc)))
        finally:
            if rx is not None:
                rx.close()
            if tx is not None:
                tx.close()
            if child is not None and child.pid is not None:
                child.join(1)
                if child.is_alive():
                    child.terminate()
                    child.join(2)
                if not child.is_alive():
                    child.close()
