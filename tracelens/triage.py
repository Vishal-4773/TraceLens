"""Local review records and rules for combining related ML alerts."""

import json
import sqlite3
from contextlib import closing

MAX_SAVED = 200
MAX_APPROVED = 30
LABELS = ("Unreviewed", "Expected", "Unexpected", "Uncertain")


def margin_text(score):
    """Keep the sign of a near-zero score visible without displaying negative zero."""
    return f"{score:+.1g}" if 0 < abs(score) < 0.0001 else f"{score:+.4f}"


def valid_measurement(value):
    # Counts and rates are bounded well inside the learner's float32 range.
    return type(value) in (float, int) and 0 <= value <= 2**64


def priority(score):
    """UI buckets for sorting review effort, not threat probabilities."""
    return "High" if score <= -0.08 else "Medium" if score <= -0.02 else "Low"


def family(context):
    for start, title in (
        ("disk ", "Disk"),
        ("received ", "Network"),
        ("sent ", "Network"),
        ("starts ", "Apps"),
        ("exits ", "Apps"),
        ("folder changes ", "Files"),
        ("CPU ", "CPU"),
        ("RAM ", "Memory"),
    ):
        if context.startswith(start):
            return title
    return "Activity"


def add_case(groups, case, now):
    """Newest first. Keep the most negative sample and its corresponding context."""
    group_type = family(case.context)
    if group_type != "Activity" and not case.synthetic:
        for past in list(groups):
            if not 0 <= now - past.last_seen <= 10:
                break
            if (
                past.closed
                or past.feedback != "Unreviewed"
                or past.synthetic
                or now - past.first_seen > 60
                or family(past.context) != group_type
            ):
                continue
            groups.remove(past)
            past.last_seen, past.last_stamp = now, case.stamp
            past.intervals += 1
            past.events = (past.events + case.events)[-100:]
            if case.score < past.score:
                past.score, past.stamp = case.score, case.stamp
                past.context, past.features = case.context, case.features
            groups.appendleft(past)
            return past, False
    case.first_seen = case.last_seen = now
    case.first_stamp = case.last_stamp = case.stamp
    groups.appendleft(case)
    return case, True


class ReviewBook:
    """Open a short-lived connection in the caller's thread. No event text on disk."""

    def __init__(self, path, key, fields):
        self.path, self.key, self.fields = path, key, tuple(fields)

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=0.4)
        try:
            conn.execute("""CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY, profile TEXT NOT NULL, uid TEXT NOT NULL,
            label TEXT NOT NULL, approved INTEGER NOT NULL, payload TEXT NOT NULL,
            UNIQUE(profile, uid))""")
        except sqlite3.Error:
            conn.close()
            raise
        return conn

    def _row(self, values):
        x = [values[k] for k in self.fields]
        if any(not valid_measurement(v) for v in x):
            raise ValueError("Invalid activity measurements.")
        return x

    def save(self, case):
        if case.synthetic or case.feedback not in LABELS:
            raise ValueError("Only live activity can be saved.")
        approved = case.feedback == "Expected" and case.approved
        x = self._row(case.features)
        payload = json.dumps(
            dict(
                stamp=case.stamp,
                score=case.score,
                context=case.context,
                features=dict(zip(self.fields, x)),
                first_stamp=case.first_stamp,
                last_stamp=case.last_stamp,
                intervals=case.intervals,
            ),
            allow_nan=False,
        )
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM reviews WHERE profile=? AND uid=?", (self.key, case.uid))
            if case.feedback == "Unreviewed":
                return
            if (
                approved
                and db.execute(
                    "SELECT COUNT(*) FROM reviews WHERE profile=? AND approved=1", (self.key,)
                ).fetchone()[0]
                >= MAX_APPROVED
            ):
                raise ValueError("30 approved examples already saved. Uncheck an older one first.")
            db.execute(
                "INSERT INTO reviews(profile,uid,label,approved,payload) VALUES (?,?,?,?,?)",
                (self.key, case.uid, case.feedback, int(approved), payload),
            )
            # Never silently drop explicit training approvals.
            db.execute(
                """DELETE FROM reviews WHERE id IN
                (SELECT id FROM reviews WHERE profile=? ORDER BY approved DESC,id DESC
                 LIMIT -1 OFFSET ?)""",
                (self.key, MAX_SAVED),
            )

    def records(self, approved_only=False):
        if not self.path.exists():
            return []
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT uid,label,approved,payload FROM reviews
                WHERE profile=? AND (?=0 OR (approved=1 AND label='Expected'))
                ORDER BY id DESC LIMIT ?""",
                (self.key, int(approved_only), MAX_APPROVED if approved_only else MAX_SAVED),
            ).fetchall()
        out = []
        for uid, label, approved, payload in rows:
            try:
                item = json.loads(payload)
                if not isinstance(item, dict) or set(item) != {
                    "stamp",
                    "score",
                    "context",
                    "features",
                    "first_stamp",
                    "last_stamp",
                    "intervals",
                }:
                    continue
                item["features"] = dict(zip(self.fields, self._row(item["features"])))
                if (
                    label not in LABELS[1:]
                    or not isinstance(uid, str)
                    or type(item["score"]) not in (float, int)
                    or not -1 <= item["score"] < 0
                    or not all(
                        isinstance(item[k], str)
                        for k in ("context", "stamp", "first_stamp", "last_stamp")
                    )
                    or type(item["intervals"]) is not int
                    or item["intervals"] < 1
                ):
                    continue
                item.update(
                    uid=uid, feedback=label, approved=bool(approved and label == "Expected")
                )
                out.append(item)
            except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
                continue
        return out

    def training(self):
        return [self._row(r["features"]) for r in self.records(True)]
