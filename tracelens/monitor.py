"""System snapshots, Windows subscriptions, SQLite telemetry and anomaly model."""

import json
import math
import ntpath
import os
import sqlite3
import statistics
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

try:
    import psutil
    from PySide6 import QtCore as C
except ImportError as exc:
    raise ImportError(
        f"{exc}. Install dependencies with py -m pip install -r requirements.txt"
    ) from exc

from .insights import Resources
from .performance import ERRORS, Sampler, next_deadline
from .triage import ReviewBook, valid_measurement

WINDOW = 1
BASELINE = 40
TRAIN = 30
TARGET = 300
STAGES = (TRAIN, 100, 200, TARGET)
HISTORY = 8640  # about 2 hours 24 minutes of one-second samples per profile
LIMIT = 2500  # avoid continuously listing huge directories
PRIMARY = ("CPU %", "RAM %", "starts", "exits", "folder changes")
OPTIONAL = {
    "disk": ("disk read KiB/s", "disk write KiB/s"),
    "network": ("received KiB/s", "sent KiB/s"),
}


def safe(value, limit=100):
    """Strip terminal control characters from names originating outside this program."""
    return "".join(c if c.isprintable() else "?" for c in str(value))[:limit]


def folder_state(folder):
    """Take a metadata-only snapshot of direct, regular files. Do not follow links."""
    found = {}
    with os.scandir(folder) as entries:
        for count, entry in enumerate(entries, 1):
            if count > LIMIT:
                raise ValueError(f"Choose a smaller --folder (maximum {LIMIT} direct entries).")
            try:
                if entry.is_file(follow_symlinks=False):
                    stat = entry.stat(follow_symlinks=False)
                    found[entry.name] = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            except FileNotFoundError:
                continue
    return found


def folder_diff(old, new):
    return {
        "FILE ADDED": new.keys() - old.keys(),
        "FILE REMOVED": old.keys() - new.keys(),
        "FILE CHANGED": {k for k in new.keys() & old.keys() if new[k] != old[k]},
    }


def io_snapshot():
    counters = {}
    for name, func, columns in [
        ("disk", psutil.disk_io_counters, ("read_bytes", "write_bytes")),
        ("network", psutil.net_io_counters, ("bytes_recv", "bytes_sent")),
    ]:
        try:
            value = func()
            if value is not None:
                counters[name] = tuple(getattr(value, key) for key in columns)
        except (OSError, psutil.Error, NotImplementedError, RuntimeError):
            pass
    return counters


def feature_names(sources):
    return PRIMARY + tuple(k for source in sources for k in OPTIONAL[source])


def make_features(cpu, memory, counts, before, after, sources, seconds):
    if not 0.8 * WINDOW <= seconds <= 1.3 * WINDOW:
        raise ValueError("sample outside the allowed timing range")
    row = [round(cpu, 2), round(memory, 2), counts["starts"], counts["exits"], counts["changes"]]
    for key in sources:
        if key not in before or key not in after:
            raise ValueError(f"{key} counter unavailable")
        for initial, final in zip(before[key], after[key]):
            if final < initial:
                raise ValueError(f"{key} counter reset")
            row.append(round((final - initial) / (seconds * 1024), 3))
    if not all(math.isfinite(n) and n >= 0 for n in row):
        raise ValueError("invalid system measurement")
    return row


def book_path():
    root = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    return (
        (Path(root) if root else Path.home() / ".local" / "share") / "TraceLens" / "live_v1.sqlite3"
    )


class Store:
    """Persist only aggregate data. Reload numeric rows, never serialized executable models."""

    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=4)
        # Avoid creating and deleting a rollback journal for every one-second write.
        # Retain full commit durability, even when switching to WAL is unavailable.
        try:
            self.db.execute("PRAGMA journal_mode=WAL").fetchone()
        except sqlite3.OperationalError:
            pass
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS samples(
                id INTEGER PRIMARY KEY, profile TEXT NOT NULL, utc TEXT NOT NULL,
                values_json TEXT NOT NULL, state TEXT NOT NULL, margin REAL);
            CREATE INDEX IF NOT EXISTS by_profile ON samples(profile,id);
            CREATE TABLE IF NOT EXISTS daily_v2(
                profile TEXT NOT NULL, day TEXT NOT NULL, samples INTEGER NOT NULL,
                scored INTEGER NOT NULL, flagged INTEGER NOT NULL, cpu REAL NOT NULL,
                ram REAL NOT NULL, changes INTEGER NOT NULL, PRIMARY KEY(profile,day));
            CREATE TABLE IF NOT EXISTS expansion(
                profile TEXT NOT NULL, pos INTEGER NOT NULL, values_json TEXT NOT NULL,
                PRIMARY KEY(profile,pos));
            CREATE TABLE IF NOT EXISTS baselines(profile TEXT PRIMARY KEY, rows_json TEXT NOT NULL);
        """)

    def load(self, key, width):
        row = self.db.execute("SELECT rows_json FROM baselines WHERE profile=?", (key,)).fetchone()
        if row is None:
            return []
        data = json.loads(row[0])
        if (
            not isinstance(data, list)
            or len(data) > BASELINE
            or any(
                not isinstance(r, list)
                or len(r) != width
                or any(not valid_measurement(n) for n in r)
                for r in data
            )
        ):
            raise ValueError("Unexpected baseline format. Use a new --profile.")
        return data

    def extra(self, key, width):
        rows = self.db.execute(
            "SELECT values_json FROM expansion WHERE profile=? ORDER BY pos LIMIT ?",
            (key, TARGET - TRAIN),
        )
        values = [json.loads(r[0]) for r in rows]
        if any(
            not isinstance(r, list) or len(r) != width or any(not valid_measurement(x) for x in r)
            for r in values
        ):
            raise ValueError("Invalid expansion data. Choose a new profile.")
        return values

    def save(self, key, names, values, result, margin, learn_rows, extra=None, *, captured=None):
        stamp = (captured or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        with self.db:
            if len(values) >= 5 and tuple(names[:5]) == PRIMARY:
                day = (captured or datetime.now(timezone.utc)).astimezone().date().isoformat()
                self.db.execute(
                    """INSERT INTO daily_v2 VALUES (?,?,1,?,?,?,?,?)
                    ON CONFLICT(profile,day) DO UPDATE SET samples=samples+1,
                    scored=scored+excluded.scored, flagged=flagged+excluded.flagged,
                    cpu=cpu+excluded.cpu,ram=ram+excluded.ram,changes=changes+excluded.changes""",
                    (
                        key,
                        day,
                        int(margin is not None),
                        int(result == "REVIEW"),
                        values[0],
                        values[1],
                        values[4],
                    ),
                )
                self.db.execute(
                    """DELETE FROM daily_v2 WHERE profile=? AND day IN
                  (SELECT day FROM daily_v2 WHERE profile=? ORDER BY day DESC LIMIT -1 OFFSET 30)""",
                    (key, key),
                )
            if extra is not None:
                pos, vector = extra
                self.db.execute(
                    "INSERT OR IGNORE INTO expansion VALUES (?,?,?)",
                    (key, pos, json.dumps(vector, allow_nan=False)),
                )
            if learn_rows is not None:
                self.db.execute(
                    "INSERT OR REPLACE INTO baselines VALUES (?,?)", (key, json.dumps(learn_rows))
                )
            self.db.execute(
                "INSERT INTO samples(profile,utc,values_json,state,margin) VALUES(?,?,?,?,?)",
                (key, stamp, json.dumps(dict(zip(names, values))), result, margin),
            )
            self.db.execute(
                """DELETE FROM samples WHERE profile=? AND id <=
                (SELECT id FROM samples WHERE profile=? ORDER BY id DESC LIMIT 1 OFFSET ?)""",
                (key, key, HISTORY),
            )

    def daily(self, key):
        return [
            dict(
                date=day,
                samples=n,
                scored=scored,
                flagged=flags,
                cpu_avg=round(cpu / n, 1),
                ram_avg=round(ram / n, 1),
                changes=changes,
            )
            for day, n, scored, flags, cpu, ram, changes in self.db.execute(
                "SELECT day,samples,scored,flagged,cpu,ram,changes FROM daily_v2 WHERE profile=? AND samples>0 ORDER BY day DESC LIMIT 30",
                (key,),
            )
        ]

    def recent(self, key):
        return self.db.execute(
            """SELECT utc,values_json,state,margin FROM samples
             WHERE profile=? ORDER BY id DESC LIMIT 200""",
            (key,),
        ).fetchall()[::-1]

    def history(self, key, fields, notify):
        """One damaged history record must not stop unrelated live sampling."""
        saved = []
        skipped = 0
        for ts, payload, state, margin in reversed(self.recent(key)):
            try:
                instant = datetime.fromisoformat(ts)
                values = json.loads(payload)
                if (
                    instant.tzinfo is None
                    or not isinstance(values, dict)
                    or set(values) != set(fields)
                    or not all(valid_measurement(x) for x in values.values())
                    or not isinstance(state, str)
                ):
                    raise ValueError
                if state in ("Typical", "REVIEW"):
                    if (
                        type(margin) not in (int, float)
                        or not -1 <= margin <= 1
                        or (margin < 0) != (state == "REVIEW")
                    ):
                        raise ValueError
                elif margin is not None or not state.startswith(("LEARNING", "BASELINE READY")):
                    raise ValueError
                stamp = instant.astimezone().strftime("%d %b  %H:%M:%S")
            except (TypeError, ValueError, OverflowError, OSError, RecursionError):
                skipped += 1
                continue
            saved.append((stamp, values, state, margin))
        if skipped:
            notify(f"Skipped {skipped} unreadable history record(s). Live monitoring continues.")
        return saved


def profile_id(profile, folder, names):
    raw = json.dumps(["TraceLens-v1", profile, os.path.normcase(str(folder)), names, WINDOW])
    return sha256(raw.encode("utf-8")).hexdigest()


def forest_class():
    # Import numerical libraries off the UI thread when starting live monitoring.
    from sklearn.ensemble import IsolationForest

    return IsolationForest


class Learner:
    def __init__(self, names, rows, notify):
        self.notify = notify
        self.names = names
        self.rows = rows
        self.model = None
        self.medians = []
        self.fit_if_ready()

    def training_rows(self):
        return self.rows[:TRAIN]

    def fit_if_ready(self):
        if len(self.rows) < BASELINE:
            return
        train = self.training_rows()
        if len({tuple(r) for r in train}) < 5:
            return
        self.fitted_rows = train
        self.model = forest_class()(n_estimators=150, contamination=0.05, random_state=24)
        self.model.fit(train)
        self.medians = [statistics.median(group) for group in zip(*train)]
        check = self.rows[TRAIN:]
        flagged = int((self.model.predict(check) < 0).sum())
        self.notify(
            f"ML READY  Trained on {len(train)} samples. Flagged {flagged}/{len(check)} initial check intervals."
        )

    def observe(self, row):
        if self.model is None:
            self.rows.append(row)
            self.rows = self.rows[-BASELINE:]
            self.fit_if_ready()
            if self.model is not None:
                return "BASELINE READY", None
            if len(self.rows) == BASELINE:
                return "LEARNING - need more varied activity", None
            return f"LEARNING {len(self.rows)}/{BASELINE}", None
        margin = float(self.model.decision_function([row])[0])
        return ("REVIEW" if margin < 0 else "Typical"), margin

    def context(self, row):
        # Comparisons aid human review. These are not model feature attributions.
        cols = list(zip(*self.fitted_rows))
        differences = []
        for label, value, mid, col in zip(self.names, row, self.medians, cols):
            if max(col) == min(col):
                continue
            gap = abs(value - mid) / (max(col) - min(col))
            differences.append((gap, f"{label} {value:g} (usual median {mid:g})"))
        return " | ".join(text for _, text in sorted(differences, reverse=True)[:2])


class LiveLearner(Learner):
    """Keep the 10 check rows out of every fit. The synthetic lab uses Learner."""

    def __init__(self, names, rows, notify, extra, approved):
        self.extra, self.approved = list(extra), list(approved)
        self.pending = None
        super().__init__(names, rows, notify)

    @property
    def collected(self):
        return TRAIN + len(self.extra)

    @property
    def stage(self):
        return max(n for n in STAGES if n <= self.collected)

    def training_rows(self):
        return self.rows[:TRAIN] + self.extra[: self.stage - TRAIN] + self.approved

    def adapt(self, approved):
        if self.approved != approved:
            self.approved = list(approved)
            self.fit_if_ready()

    def observe(self, row, grow=True):
        self.pending = None
        state, margin = super().observe(row)
        if grow and state == "Typical" and self.collected < TARGET:
            # Cap repeated identical vectors. A stationary desktop is not a varied baseline.
            if self.extra.count(row) + self.rows[:TRAIN].count(row) < 5:
                self.extra.append(row)
                self.pending = (len(self.extra), row)
                if self.collected in STAGES:
                    self.fit_if_ready()
        return state, margin


def windows_message(xml, folder):
    """Keep only the relevant fields from newly delivered Windows records."""
    root = ET.fromstring(xml)
    namespace = "{http://schemas.microsoft.com/win/2004/08/events/event}"
    system = root.find(namespace + "System")
    if system is None:
        return None
    eid = int(system.findtext(namespace + "EventID") or "0")
    provider = system.find(namespace + "Provider")
    name = provider.get("Name", "") if provider is not None else ""
    data = {
        d.get("Name", ""): (d.text or "")
        for d in root.findall(namespace + "EventData/" + namespace + "Data")
        if d.get("Name")
    }
    if name == "Microsoft-Windows-Windows Defender":
        label = {
            1116: "Detection",
            1117: "Action logged",
            1118: "Action failed",
            1119: "Critical action error",
        }.get(eid)
        if not label:
            return None
        fields = [
            safe(data[k], 80) for k in ("Threat Name", "Action Name", "Error Code") if data.get(k)
        ]
        return (
            f"DEFENDER {eid}  {label}. "
            + " ".join(fields)
            + " Check Windows Security > Protection history."
        )
    if name.casefold() == "msiinstaller" and eid == 11707:
        return "MSI 11707  Windows Installer reported a successful installation. See the Application log."
    if (
        name != "Microsoft-Windows-Security-Auditing"
        or eid != 4663
        or data.get("ObjectType") != "File"
    ):
        return None
    target = ntpath.normpath(data.get("ObjectName", ""))
    if ntpath.normcase(ntpath.dirname(target)) != ntpath.normcase(ntpath.normpath(str(folder))):
        return None
    mask = int(data.get("AccessMask") or "0", 0)
    rights = [
        op for flag, op in ((1, "read/list"), (2, "write/add"), (4, "append/add")) if mask & flag
    ]
    if not rights:
        return None
    app = ntpath.basename(data.get("ProcessName", "")) or "unknown process"
    return f"AUDIT 4663  {safe(app)} used {', '.join(rights)} on {safe(ntpath.basename(target))}"


class WindowsEvents:
    """Best-effort pull subscriptions to new records on Windows. No policy changes."""

    def __init__(self, folder, audit, notify):
        self.notify = notify
        self.folder = folder
        self.channels = {}
        if os.name != "nt":
            self.notify("Windows logs unavailable on this platform. System sampling still works.")
            return
        try:
            import win32event
            import win32evtlog
        except ImportError:
            self.notify("Windows logs unavailable. For Windows events install pywin32 and restart.")
            return
        self.api = win32evtlog
        self.wait = win32event
        targets = [
            (
                "Defender",
                "Microsoft-Windows-Windows Defender/Operational",
                "*[System[(EventID=1116 or EventID=1117 or EventID=1118 or EventID=1119)]]",
            ),
            ("MSI", "Application", "*[System[Provider[@Name='MsiInstaller'] and EventID=11707]]"),
        ]
        if audit:
            targets.append(("File audit", "Security", "*[System[EventID=4663]]"))
        for label, channel, query in targets:
            try:
                signal = win32event.CreateEvent(None, False, False, None)
                subscription = self.api.EvtSubscribe(
                    channel, self.api.EvtSubscribeToFutureEvents, SignalEvent=signal, Query=query
                )
                self.channels[label] = (signal, subscription)
                self.notify(f"{label}  Listening for new Windows events.")
            except Exception as exc:
                self.notify(f"{label} log unavailable ({safe(exc)}). Other monitoring continues.")
        if audit:
            self.notify(
                "Read events require existing file-system auditing and a matching folder audit rule."
            )

    def poll(self):
        for label, (signal, subscription) in list(self.channels.items()):
            try:
                if self.wait.WaitForSingleObject(signal, 0) != 0:
                    continue
                printed = 0
                # Bound the work per second on machines with busy Security logs.
                for _ in range(8):
                    try:
                        batch = self.api.EvtNext(subscription, 32, 0, 0)
                    except Exception as exc:
                        if getattr(exc, "winerror", None) in (259, 1460):
                            break
                        raise
                    if not batch:
                        break
                    for event in batch:
                        try:
                            msg = windows_message(
                                self.api.EvtRender(event, self.api.EvtRenderEventXml), self.folder
                            )
                        except (ET.ParseError, ValueError):
                            self.notify(f"{label}  A record could not be parsed.")
                            continue
                        if msg:
                            if printed < 8:
                                self.notify(msg)
                            printed += 1
                else:
                    self.wait.SetEvent(signal)
                    self.notify(f"{label}  High event volume. Some records may be delayed.")
                if printed > 8:
                    self.notify(
                        f"{label}  {printed - 8} more messages omitted. Review Event Viewer for details."
                    )
            except Exception as exc:
                self.notify(f"{label} stream stopped ({safe(exc)}). Other monitoring continues.")
                del self.channels[label]


# ----- Sampling, isolated from the UI thread -----------------------------------
def clock():
    return datetime.now().strftime("%H:%M:%S")


def processes(detailed=True):
    if hasattr(psutil.process_iter, "cache_clear"):
        psutil.process_iter.cache_clear()
    data = {}
    columns = ["pid", "name", "create_time"]
    if detailed:
        columns.extend(["ppid", "memory_info", "status", "cpu_times"])
    elif os.name != "nt":
        columns.append("status")  # Keep filtering zombies on Unix.
    for p in psutil.process_iter(columns, ad_value=None):
        try:
            snap = getattr(p, "snapshot", None)
            item = snap.as_dict() if snap is not None else p.info
            if item.get("status") == getattr(psutil, "STATUS_ZOMBIE", "zombie"):
                continue
            pid, born = item["pid"], item.get("create_time")
            ram, t = item.get("memory_info"), item.get("cpu_times")
            usage = t.user + t.system if t is not None and pid else None
            data[(pid, born)] = (
                safe(item["name"] or "Unavailable"),
                item.get("ppid"),
                ram.rss if ram else None,
                str(item.get("status") or "Unknown"),
                usage,
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return data


def process_rows(previous, current, elapsed):
    rows = []
    cores = psutil.cpu_count() or 1
    for key, (name, parent, mem, status, t) in current.items():
        pid, born = key
        old = previous[key][-1] if key in previous else None
        pct = None
        if old is not None and t is not None and elapsed > 0 and t >= old:
            pct = min(100.0, 100.0 * (t - old) / elapsed / cores)
        rows.append((name, pid, pct, mem, parent, status, born))
    return rows


def changes(old, current, old_files, new_files):
    added = current.keys() - old.keys()
    removed = old.keys() - current.keys()
    files = folder_diff(old_files, new_files)
    news = []
    for event, names in files.items():
        for name in sorted(names)[:20]:
            news.append(("File", event.capitalize(), safe(name, 210)))
        if len(names) > 20:
            news.append(("File", event.capitalize(), f"{len(names) - 20} additional changes"))
    for label, keys, records in [("App started", added, current), ("App exited", removed, old)]:
        for k in sorted(keys, key=lambda k: k[0])[:20]:
            news.append(("App", label, f"{records[k][0]}   /   PID {k[0]}"))
        if len(keys) > 20:
            news.append(("App", label, f"{len(keys) - 20} additional processes"))
    return Counter(
        starts=len(added),
        exits=len(removed),
        changes=sum(map(len, files.values())),
        modified=len(files["FILE CHANGED"]),
        removed=len(files["FILE REMOVED"]),
    ), news


class Collector(C.QThread):
    """Only this thread accesses its SQLite connection and Windows log handles."""

    packet = C.Signal(str, object)

    def __init__(self, folder, profile, audit):
        super().__init__()
        self.folder = folder
        self.profile = profile
        self.audit = audit
        self.cancel = threading.Event()
        self.details = threading.Event()
        self.freeze = threading.Event()
        self.reload_reviews = threading.Event()
        self.review_retry = 0.0

    def notify(self, text):
        self.packet.emit("notice", (clock(), text))

    def approvals(self):
        try:
            result = self.book.training()
            self.review_retry = 0.0
            return result
        except (OSError, sqlite3.Error, ValueError):
            if not self.review_retry:
                self.notify(
                    "Review data unavailable. Continuing without approved examples and retrying."
                )
            self.review_retry = time.monotonic() + 10
            return []

    def run(self):
        db = None
        display = None
        try:
            if self.folder == (Path.home() / "TraceLab").resolve():
                self.folder.mkdir(exist_ok=True)
            if not self.folder.is_dir():
                raise ValueError("Folder not found. Choose an existing folder.")
            if self.folder == book_path().parent.resolve():
                raise ValueError("Use a folder separate from the TraceLens database.")
            files = folder_state(self.folder)
            # The first device sample does not have to wait for the ML runtime.
            display = threading.Thread(target=self.display_loop, name="TraceLens-performance")
            display.start()
            threading.Thread(target=self.app_loop, daemon=True, name="TraceLens-apps").start()
            forest_class()
            if self.cancel.is_set():
                return
            sources = tuple(io_snapshot())
            fields = feature_names(sources)
            key = profile_id(self.profile, self.folder, fields)
            db = Store(book_path())
            self.book = ReviewBook(book_path().with_name("reviews_v1.sqlite3"), key, fields)
            try:
                reviews = self.book.records()
            except (sqlite3.Error, OSError, ValueError):
                self.notify("Saved reviews are unavailable. Live monitoring continues.")
                reviews = []
            self.packet.emit("profile_ready", (self.book, reviews))
            seed = db.load(key, len(fields))
            extra = db.extra(key, len(fields)) if len(seed) == BASELINE else []
            learner = LiveLearner(fields, seed, self.notify, extra, self.approvals())
            self.packet.emit("growth", (learner.collected, learner.stage, len(learner.approved)))
            saved = db.history(key, fields, self.notify)
            self.packet.emit("days", db.daily(key))
            logs = WindowsEvents(self.folder, self.audit, self.notify)
            previous = processes(self.details.is_set())
            self.packet.emit(
                "ready",
                (
                    saved,
                    len(learner.rows),
                    learner.model is not None,
                    tuple(logs.channels),
                    sources,
                    len(files),
                    process_rows({}, previous, 0),
                ),
            )
            self.sample(db, key, fields, sources, learner, logs, previous, files)
        except Exception as exc:
            self.packet.emit("error", safe(str(exc) or type(exc).__name__, 300))
        finally:
            self.cancel.set()
            if display is not None and display.is_alive():
                display.join()
            if db:
                db.db.close()

    def app_loop(self):
        monitor = Resources()
        failed = False
        while not self.cancel.is_set():
            try:
                self.packet.emit("resources", monitor.sample())
                failed = False
            except (*ERRORS, ValueError, TypeError) as exc:
                if not failed:
                    self.notify(f"App breakdown unavailable ({type(exc).__name__}). Retrying.")
                failed = True
            self.cancel.wait(3)

    def display_loop(self):
        # PDH and the psutil CPU baseline stay on their owning thread.
        sampler = None
        while not self.cancel.is_set():
            try:
                sampler = Sampler(self.notify)
                psutil.cpu_percent(None)
                target = time.monotonic() + 1
                while not self.cancel.wait(max(0, target - time.monotonic())):
                    cpu = psutil.cpu_percent(None)
                    snapshot = sampler.read(cpu, psutil.virtual_memory())
                    self.packet.emit("performance", (clock(), snapshot))
                    target = next_deadline(target, time.monotonic())
            except ERRORS as exc:
                self.notify(f"Performance readings unavailable ({type(exc).__name__}). Retrying.")
                self.cancel.wait(2)
            finally:
                if sampler is not None:
                    sampler.close()
                    sampler = None

    def sample(self, db, key, fields, sources, learner, logs, previous, files):
        initial = io_snapshot()
        psutil.cpu_percent(None)
        started = last = time.monotonic()
        counts = Counter()
        cpu_total = 0.0
        target = started + 1
        while not self.cancel.is_set():
            # The model window never shortens the one-second display cadence.
            ready_at = time.monotonic()
            if ready_at >= target:
                target = max(ready_at, last + 0.8)
            if self.cancel.wait(max(0, target - ready_at)):
                return
            cpu = psutil.cpu_percent(None)
            ram = psutil.virtual_memory()
            now = time.monotonic()
            target = next_deadline(target, now)
            dt, duration = now - last, now - started
            finish_window = dt >= 2.6 or duration >= WINDOW - 0.25
            # System-wide totals are needed only at the ML window boundaries.
            if finish_window:
                end_io = io_snapshot()
            captured = datetime.now(timezone.utc)
            local = captured.astimezone()
            stamp = local.strftime("%H:%M:%S")
            logs.poll()
            new, new_files = processes(self.details.is_set()), folder_state(self.folder)
            items, events = changes(previous, new, files, new_files)
            counts.update(items)
            cpu_total += dt * cpu
            if self.cancel.is_set():
                return
            self.packet.emit(
                "tick",
                {
                    "stamp": stamp,
                    "processes": process_rows(previous, new, dt),
                    "events": events,
                    "installers": tuple(
                        n
                        for n, meta in new_files.items()
                        if n.casefold().endswith((".msi", ".exe")) and files.get(n) != meta
                    ),
                    "changes": items["changes"],
                    "rewrites": items["modified"] + items["removed"] if 0.8 <= dt <= 1.3 else 0,
                    "starts": items["starts"] if 0.8 <= dt <= 1.3 else 0,
                    "files": len(new_files),
                    "channels": tuple(logs.channels),
                },
            )
            previous, files, last = new, new_files, now
            if not finish_window:
                continue
            try:
                if dt >= 2.6:
                    raise ValueError("sampling delayed or device asleep")
                row = make_features(
                    cpu_total / duration, ram.percent, counts, initial, end_io, sources, duration
                )
            except ValueError as exc:
                self.notify(f"Interval skipped  {exc}")
                self.packet.emit("skipped", None)
            else:
                learning = learner.model is None
                refresh = self.reload_reviews.is_set() or (0 < self.review_retry <= now)
                if refresh:
                    self.reload_reviews.clear()
                    learner.adapt(self.approvals())
                state, score = learner.observe(row, grow=not self.freeze.is_set())
                db.save(
                    key,
                    fields,
                    row,
                    state,
                    score,
                    learner.rows if learning else None,
                    learner.pending,
                    captured=captured,
                )
                self.packet.emit("days", db.daily(key))
                if refresh or learner.pending or state == "BASELINE READY":
                    self.packet.emit(
                        "growth", (learner.collected, learner.stage, len(learner.approved))
                    )
                summary = (
                    local.strftime("%d %b  %H:%M:%S"),
                    dict(zip(fields, row)),
                    state,
                    score,
                )
                detail = learner.context(row) if state == "REVIEW" else ""
                self.packet.emit("summary", (summary, len(learner.rows), detail, now))
            started, initial, counts, cpu_total = now, end_io, Counter(), 0.0
