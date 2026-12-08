"""Local pulse archive. All timestamps are UTC milliseconds and volumes are m³."""

import itertools
import math
import re
import sqlite3
from bisect import bisect_right
from collections import deque
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

HOUR = 3_600_000
START_FACTOR = 31.4
DEFAULT_PRICE = 3.20
MAX_PRICE = 1000.0
PACKET = re.compile(r"([0-9a-f]{8}):(\d{1,19}):(\d{1,19})")


def reading_reminder_day(local_now: datetime) -> date:
    """Use the local day starting at 09:00 for reminders."""
    return (local_now - timedelta(hours=9)).date()


def reading_reminder_dates(anchor: date, today: date, interval: int):
    """Return the latest due date and the next date, on the original cadence."""
    elapsed_intervals = max(0, (today - anchor).days // interval)
    latest = anchor + timedelta(days=elapsed_intervals * interval)
    return (latest if elapsed_intervals else None), latest + timedelta(days=interval)


class Curve:
    def __init__(self, anchors):
        self.anchors = anchors
        self.times = [a[0] for a in anchors]
        self.factor = START_FACTOR
        self.unallocated = [0.0]
        self.reference_pulses = 0
        self.reference_litres = 0.0
        for (_, pa, va), (_, pb, vb) in itertools.pairwise(anchors):
            volume = vb - va
            pulses = pb - pa
            self.unallocated.append(
                self.unallocated[-1] + (volume if pulses == 0 else 0)
            )
            if pulses > 0 and volume > 0:
                self.reference_pulses += pulses
                self.reference_litres += volume * 1000
        if self.reference_litres:
            self.factor = self.reference_pulses / self.reference_litres

    def calibration(self, pulses):
        if not self.anchors:
            return "awaiting_first_reading", None, None
        first_p = self.anchors[0][1]
        if self.reference_litres:
            return "calibrated", round(self.reference_litres, 6), self.reference_pulses
        due = pulses is not None and pulses - first_p >= 100 * START_FACTOR
        return ("second_reading_due" if due else "using_initial_factor"), None, None

    def point(self, t, p):
        i = bisect_right(self.times, t) - 1
        if i < 0 or p is None:
            return None, 0.0, "no reference"
        ta, pa, va = self.anchors[i]
        if t == ta:
            v, status = va, "observed"
        elif i + 1 == len(self.anchors):
            v = va + (p - pa) / (1000 * self.factor)
            status = "estimated"
        else:
            _, pb, vb = self.anchors[i + 1]
            if pb == pa and vb != va:
                return None, va - self.anchors[0][2], "measurement gap"
            v = va if pb == pa else va + (vb - va) * (p - pa) / (pb - pa)
            status = "reconciled"
        return v, v - self.anchors[0][2], status


def deviation(estimate, reference, actual):
    if estimate is None or reference is None or actual is None:
        return None, None
    difference = (estimate - actual) * 1000
    litres = (actual - reference) * 1000
    return round(difference, 3), round(
        100 * difference / litres, 3
    ) if litres > 0 else None


class Flow:
    """Use only increments observed within one uninterrupted Feather session."""

    WINDOW = 60_000

    def __init__(self):
        self.samples = deque()
        self.session = self.start = self.previous = None
        self.first_flow = self.last_flow = None

    def observe(self, t, session, pulses):
        if session is None or session != self.session:
            self.samples.clear()
            self.first_flow = self.last_flow = None
            self.session, self.start, self.previous = session, t, pulses
            return
        delta = pulses - self.previous
        self.previous = pulses
        if delta > 0:
            if self.last_flow is None or t - self.last_flow > self.WINDOW:
                self.first_flow = t
            self.last_flow = t
            self.samples.append((t, delta))

    def values(self, t, factor, alert_after=2 * HOUR):
        while self.samples and self.samples[0][0] <= t - self.WINDOW:
            self.samples.popleft()
        if self.session is None or t - self.start < self.WINDOW:
            return None, None
        active = self.last_flow is not None and t - self.last_flow <= self.WINDOW
        sustained = bool(active and self.last_flow - self.first_flow >= alert_after)
        return round(sum(n for _, n in self.samples) / factor, 3), sustained


class UnusualReading(ValueError):
    def __init__(self, actual, estimate):
        super().__init__("unusual_reading")
        self.values = {"actual": f"{actual:.1f}", "estimate": f"{estimate:.1f}"}


class Archive:
    def __init__(self, path):
        self.path = path

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def migrate_from(self, legacy_path):
        """Move a closed legacy archive and keep any committed WAL transactions."""
        legacy = Path(legacy_path)
        if not legacy.exists():
            return
        target = Path(self.path)
        if target.exists():
            raise RuntimeError(
                f"Both {legacy.name} and {target.name} exist. Check the archives before continuing."
            )
        with closing(sqlite3.connect(legacy, timeout=30)) as db:
            # Switching to a rollback journal checkpoints the WAL before moving the file.
            if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise RuntimeError("The legacy archive is in use.")
        legacy.rename(target)

    def init(self):
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS points (
                  t INTEGER PRIMARY KEY, p INTEGER NOT NULL, boot TEXT NOT NULL,
                  base INTEGER NOT NULL, n INTEGER NOT NULL, online INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS readings (
                  t INTEGER PRIMARY KEY, p INTEGER NOT NULL, v REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS reading_estimates (
                  t INTEGER PRIMARY KEY, estimate REAL, reference REAL);
                CREATE TABLE IF NOT EXISTS heartbeat (
                  id INTEGER PRIMARY KEY CHECK (id=1), t INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS export_progress (
                  id INTEGER PRIMARY KEY CHECK(id=1), cursor INTEGER, revision INTEGER NOT NULL);
                INSERT OR IGNORE INTO export_progress VALUES(1,NULL,0);
                CREATE TABLE IF NOT EXISTS export_ranges (
                  start INTEGER PRIMARY KEY, stop INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS water_prices (
                  since INTEGER PRIMARY KEY, price REAL NOT NULL CHECK (price >= 0));
            """)

            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                # Between manual readings, hourly volumes are already reconciled.
                # Only estimates from the final reading onward can use a new factor.
                (latest,) = db.execute("SELECT MAX(t) FROM readings").fetchone()
                if latest is not None:
                    self.invalidate(db, latest)
                db.execute("PRAGMA user_version=1")

    @staticmethod
    def invalidate(db, start, stop=None):
        """Enqueue already published hours. The revision also fences in-flight batches."""
        (cursor,) = db.execute("SELECT cursor FROM export_progress").fetchone()
        db.execute("UPDATE export_progress SET revision=revision+1")
        if cursor is None:
            return
        (first,) = db.execute("SELECT MIN(t) FROM readings").fetchone()
        start = max(start, first) // HOUR * HOUR
        if start >= cursor:
            return
        stop = cursor if stop is None else min(cursor, stop)
        if start >= stop:
            return
        overlaps = db.execute(
            "SELECT MIN(start),MAX(stop) FROM export_ranges WHERE start<=? AND stop>=?",
            (stop, start),
        ).fetchone()
        if overlaps[0] is not None:
            db.execute(
                "DELETE FROM export_ranges WHERE start<=? AND stop>=?", (stop, start)
            )
            start, stop = min(start, overlaps[0]), max(stop, overlaps[1])
        db.execute("INSERT INTO export_ranges VALUES(?,?)", (start, stop))

    def export_batch(self, end):
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            (first,) = db.execute("SELECT MIN(t) FROM readings").fetchone()
            if first is None:
                return None
            first = first // HOUR * HOUR
            cursor, revision = db.execute(
                "SELECT cursor,revision FROM export_progress"
            ).fetchone()
            dirty = db.execute(
                "SELECT start,stop FROM export_ranges ORDER BY start LIMIT 1"
            ).fetchone()
            start, stop = dirty or (first if cursor is None else cursor, end)
            stop = min(stop, end, start + 336 * HOUR)
            if start >= stop:
                return None
            return first, start, stop, revision, bool(dirty)

    def acknowledge_export(self, start, stop, revision, dirty):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if (
                db.execute("SELECT revision FROM export_progress").fetchone()[0]
                != revision
            ):
                return
            if dirty:
                (old_stop,) = db.execute(
                    "SELECT stop FROM export_ranges WHERE start=?", (start,)
                ).fetchone()
                db.execute("DELETE FROM export_ranges WHERE start=?", (start,))
                if old_stop > stop:
                    db.execute(
                        "INSERT INTO export_ranges VALUES(?,?)", (stop, old_stop)
                    )
            else:
                db.execute("UPDATE export_progress SET cursor=?", (stop,))

    def export_cursor(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT cursor FROM export_progress").fetchone()[0]

    def repair_ranges(self, ranges):
        with closing(self.connect()) as db, db:
            for start, stop in ranges:
                self.invalidate(db, start, stop)

    @staticmethod
    def price_at(db, t):
        row = db.execute(
            "SELECT price FROM water_prices WHERE since<=? ORDER BY since DESC LIMIT 1",
            (t,),
        ).fetchone()
        return row[0] if row else DEFAULT_PRICE

    def set_price(self, t, price, explicit=False):
        if not math.isfinite(price) or not 0 <= price <= MAX_PRICE:
            raise ValueError("invalid_tariff")
        with closing(self.connect()) as db, db:
            if explicit or self.price_at(db, t) != price:
                self.invalidate(db, t)
                db.execute(
                    "INSERT OR REPLACE INTO water_prices VALUES (?,?)", (t, price)
                )

    def heartbeat(self, t):
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO heartbeat VALUES(1,?)", (t,))

    def resume(self, now):
        """Close an abruptly interrupted observation interval at its last known time."""
        with closing(self.connect()) as db, db:
            old = self.last(db, now)
            if old and old[5]:
                heartbeat = db.execute("SELECT MAX(t) FROM heartbeat").fetchone()[0]
                reading = db.execute("SELECT MAX(t) FROM readings").fetchone()[0]
                cutoff = min(now, max(old[0], heartbeat or 0, reading or 0) + 1)
                db.execute(
                    "INSERT OR REPLACE INTO points VALUES(?,?,?,?,?,0)",
                    (cutoff, *old[1:5]),
                )
            db.execute("INSERT OR REPLACE INTO heartbeat VALUES(1,?)", (now,))

    @staticmethod
    def curve(db):
        # readings.p is the durable total assembled across reader sessions by ingest().
        return Curve(db.execute("SELECT t,p,v FROM readings ORDER BY t").fetchall())

    @staticmethod
    def last(db, t):
        return db.execute(
            "SELECT * FROM points WHERE t<=? ORDER BY t DESC LIMIT 1", (t,)
        ).fetchone()

    def ingest(self, t, packet):
        # Calls are serialised by the integration; duplicate deliveries do not add water.
        with closing(self.connect()) as db, db:
            old = self.last(db, 2**63 - 1)
            if old and t < old[0]:
                return
            if packet is None:
                if not old or not old[5]:
                    return
                row = (*old[1:5], 0)
            else:
                match = PACKET.fullmatch(packet)
                if not match:
                    raise ValueError("Invalid pulse data from the Feather.")
                boot, base, n = match[1], int(match[2]), int(match[3])
                if base + n >= 2**63:
                    raise ValueError("Pulse count out of range.")
                if old is None:
                    p = base + n
                elif boot == old[2]:
                    if base != old[3] or n < old[4]:
                        raise ValueError(
                            "Inconsistent pulse counter within one boot session."
                        )
                    p = old[1] + n - old[4]
                else:
                    # Already reported pulses survive a flash checkpoint rollback.
                    p = old[1] + max(0, base - (old[3] + old[4])) + n
                row = (p, boot, base, n, 1)
            if not old or old[1:] != row:
                db.execute(
                    "INSERT OR REPLACE INTO points VALUES(?,?,?,?,?,?)", (t, *row)
                )

    def record(
        self, t, value, now, replace=False, expected=None, confirm_unusual=False
    ):
        if not math.isfinite(value) or value < 0 or t > now:
            raise ValueError("invalid_reading")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            point = self.last(db, t)
            if not point or not point[5]:
                raise ValueError("no_sample")
            existing = db.execute("SELECT v FROM readings WHERE t=?", (t,)).fetchone()
            if expected is not None and (not existing or existing[0] != expected):
                raise ValueError("reading_changed")
            if existing and existing[0] == value:
                return
            if existing and not replace:
                raise ValueError("reading_exists")
            prev = db.execute(
                "SELECT v,t,p FROM readings WHERE t<? ORDER BY t DESC LIMIT 1", (t,)
            ).fetchone()
            nxt = db.execute(
                "SELECT v,t FROM readings WHERE t>? ORDER BY t LIMIT 1", (t,)
            ).fetchone()
            if (prev and value < prev[0]) or (nxt and value > nxt[0]):
                raise ValueError("reading_order")
            curve = self.curve(db)
            if prev and not confirm_unusual:
                actual = (value - prev[0]) * 1000
                estimated = (point[1] - prev[2]) / curve.factor
                if abs(actual - estimated) > max(100, 0.5 * estimated):
                    raise UnusualReading(actual, estimated)
            if not existing:
                estimate, _, _ = curve.point(t, point[1])
                db.execute(
                    "INSERT INTO reading_estimates VALUES(?,?,?)",
                    (t, estimate, prev[0] if prev else None),
                )
            db.execute(
                "INSERT OR REPLACE INTO readings VALUES(?,?,?)", (t, point[1], value)
            )

            # Reconciliation affects the adjacent intervals. A tariff boundary in
            # those intervals can change cumulative cost for all later hours.
            start = prev[1] if prev else t
            stop = None
            if prev and nxt:
                tariff_change = db.execute(
                    "SELECT 1 FROM water_prices WHERE since>? AND since<=? LIMIT 1",
                    (start, nxt[1]),
                ).fetchone()
                if not tariff_change:
                    stop = (nxt[1] // HOUR + 1) * HOUR
            self.invalidate(db, start, stop)
            if stop is not None and not math.isclose(
                curve.factor, self.curve(db).factor, rel_tol=1e-14
            ):
                self.invalidate(db, curve.times[-1])

    def journal(self, before=None, limit=25):
        with closing(self.connect()) as db:
            rows = db.execute(
                """SELECT r.t,r.v,e.estimate,e.reference FROM readings r
                   LEFT JOIN reading_estimates e ON e.t=r.t WHERE r.t<?
                   ORDER BY r.t DESC LIMIT ?""",
                (before if before is not None else 2**63 - 1, limit),
            )
            result = []
            for t, actual, estimate, ref in rows:
                litres, percent = deviation(estimate, ref, actual)
                result.append(
                    {
                        "t": t,
                        "actual": actual,
                        "estimate": estimate,
                        "litres": litres,
                        "percent": percent,
                    }
                )
            return result

    def snapshot(self, now):
        with closing(self.connect()) as db:
            curve = self.curve(db)
            point = self.last(db, now)
            p = point[1] if point else None
            volume, _, quality = curve.point(now, p)
            calibration, litres, reference_pulses = curve.calibration(p)
            return {
                "calibration_status": calibration,
                "reference_litres": litres,
                "reference_pulses": reference_pulses,
                "volume": volume,
                "factor": curve.factor,
                "price": self.price_at(db, now),
                "pulses": p,
                "quality": quality,
                "online": bool(point and point[5]),
                "readings": len(curve.times),
                "last_reading_ms": curve.times[-1] if curve.times else None,
                "last_reading_m3": curve.anchors[-1][2] if curve.times else None,
                "unallocated_m3": round(curve.unallocated[-1], 6),
            }

    def hours(self, start, end):
        # End exclusive. A point exactly at hh:00 belongs to the new hour.
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            curve = self.curve(db)
            out = []
            if not curve.times:
                return out
            first = curve.times[0] // HOUR * HOUR
            changes = iter(
                db.execute(
                    "SELECT since,price FROM water_prices WHERE since<? ORDER BY since",
                    (end,),
                )
            )
            change = next(changes, None)
            rate = DEFAULT_PRICE
            billed_volume = cost_at_change = 0.0
            for hour in range(max(start, first), end, HOUR):
                t = hour + HOUR - 1
                while change and change[0] <= t:
                    # Pulses timestamped exactly at the change use the new tariff.
                    cutoff = change[0] - 1
                    before = self.last(db, cutoff)
                    _, volume_at_change, _ = curve.point(
                        cutoff, before[1] if before else None
                    )
                    cost_at_change += (volume_at_change - billed_volume) * rate
                    billed_volume, rate = volume_at_change, change[1]
                    change = next(changes, None)
                pt = self.last(db, t)
                v, total, _ = curve.point(t, pt[1] if pt else None)
                cost = cost_at_change + (total - billed_volume) * rate
                out.append(
                    (hour, v if pt and pt[5] else None, round(total, 9), round(cost, 8))
                )
            return out

    def first_hour(self):
        with closing(self.connect()) as db:
            t = db.execute("SELECT MIN(t) FROM readings").fetchone()[0]
            return None if t is None else t // HOUR * HOUR

    def history(self, start, end, limit=1000, readings_only=False):
        if end < start or not 1 <= limit <= 5000:
            raise ValueError("invalid_range")
        with closing(self.connect()) as db:
            curve = self.curve(db)
            if readings_only:
                times = db.execute(
                    "SELECT t FROM readings WHERE t BETWEEN ? AND ? ORDER BY t LIMIT ?",
                    (start, end, limit + 1),
                ).fetchall()
            else:
                times = db.execute(
                    """SELECT t FROM points WHERE t BETWEEN ? AND ?
                    UNION SELECT t FROM readings WHERE t BETWEEN ? AND ? ORDER BY t LIMIT ?""",
                    (start, end, start, end, limit + 1),
                ).fetchall()
            rows = []
            for (t,) in times[:limit]:
                pt = self.last(db, t)
                v, _, status = curve.point(t, pt[1])
                if not pt[5]:
                    status = "disconnected"
                else:
                    i = bisect_right(curve.times, t) - 1
                    if (
                        i > 0
                        and curve.times[i] == t
                        and curve.unallocated[i] > curve.unallocated[i - 1]
                    ):
                        status += (
                            " (consumption without pulses allocated to this reading)"
                        )
                    previous = self.last(db, t - 1)
                    if previous and not previous[5] and previous[1] != pt[1]:
                        status += " (pulse timing unknown during disconnection)"
                rows.append(
                    {
                        "utc_ms": t,
                        "timestamp": datetime.fromtimestamp(t / 1000, UTC).isoformat(
                            timespec="milliseconds"
                        ),
                        "pulses": pt[1],
                        "m3": None if v is None else round(v, 7),
                        "status": status,
                    }
                )
            return {
                "points": rows,
                "next_start_ms": times[limit][0] if len(times) > limit else None,
            }
