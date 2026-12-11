"""Durable budget and checkpoint prototype for the Objective 4 acceptance cases."""

from contextlib import contextmanager
from decimal import Decimal
import json
import sqlite3
from uuid import uuid4


NANOS_PER_DOLLAR = 1_000_000_000


def nanos(dollars):
    amount = Decimal(dollars) * NANOS_PER_DOLLAR
    if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
        raise ValueError(f"Invalid USD amount: {dollars}")
    return int(amount)


def usd(amount):
    return format(Decimal(amount) / NANOS_PER_DOLLAR, "f")


class Budget:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS objective (
                id INTEGER PRIMARY KEY CHECK (id = 1), cap INTEGER NOT NULL,
                retry_limit INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attempt (
                id TEXT PRIMARY KEY, step TEXT NOT NULL, maximum INTEGER NOT NULL,
                release_unknown INTEGER NOT NULL, state TEXT NOT NULL,
                charge INTEGER NOT NULL DEFAULT 0, result TEXT
            );
            CREATE TABLE IF NOT EXISTS billing (
                evidence TEXT PRIMARY KEY, attempt TEXT NOT NULL, charge INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS discovery_page (
                cursor TEXT UNIQUE NOT NULL, next_cursor TEXT, records TEXT NOT NULL
            );
        """)

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def start(self, cap, retry_limit=0):
        self.db.execute("INSERT INTO objective VALUES (1, ?, ?)", (nanos(cap), retry_limit))

    def set_cap(self, cap):
        self.db.execute("UPDATE objective SET cap = ? WHERE id = 1", (nanos(cap),))

    def balance(self):
        return self.db.execute("""
            SELECT cap,
                COALESCE(SUM(charge), 0) AS settled,
                COALESCE(SUM(maximum) FILTER (WHERE state = 'active'), 0) AS reserved,
                COALESCE(SUM(maximum) FILTER (WHERE state = 'held'), 0) AS held,
                COALESCE(SUM(maximum) FILTER (WHERE state = 'released'), 0) AS possible
            FROM objective LEFT JOIN attempt ON 1 GROUP BY objective.id
        """).fetchone()

    def available(self):
        balance = self.balance()
        return balance["cap"] - balance["settled"] - balance["reserved"] - balance["held"]

    def attempts(self, step):
        return self.db.execute("SELECT * FROM attempt WHERE step = ? ORDER BY rowid", (step,)).fetchall()

    def reserve(self, step, maximum, *, release_unknown=False, recovery_failed=False):
        if maximum is None:
            return None
        amount = nanos(maximum)
        with self.transaction():
            previous = self.attempts(step)
            if previous:
                limit = self.db.execute("SELECT retry_limit FROM objective WHERE id = 1").fetchone()[0]
                if not recovery_failed or len(previous) > limit:
                    return None
                if any(row["result"] is not None or row["state"] == "active" for row in previous):
                    return None
            if amount > self.available():
                return None
            attempt = uuid4().hex
            self.db.execute(
                "INSERT INTO attempt (id, step, maximum, release_unknown, state) VALUES (?, ?, ?, ?, 'active')",
                (attempt, step, amount, release_unknown),
            )
            return attempt

    def mark_uncertain(self, attempt):
        self.db.execute("""
            UPDATE attempt SET state = CASE WHEN release_unknown THEN 'released' ELSE 'held' END
            WHERE id = ? AND state = 'active' AND result IS NULL
        """, (attempt,))

    def save_result(self, attempt, result):
        self.db.execute("""
            UPDATE attempt SET result = ?, state = CASE WHEN state = 'settled' THEN state ELSE 'held' END
            WHERE id = ? AND result IS NULL
        """, (json.dumps(result, allow_nan=False), attempt))

    def settle(self, attempt, evidence, charge):
        amount = nanos(charge)
        with self.transaction():
            previous = self.db.execute("SELECT attempt, charge FROM billing WHERE evidence = ?", (evidence,)).fetchone()
            if previous is not None:
                if tuple(previous) != (attempt, amount):
                    raise ValueError("Conflicting values for the same billing evidence")
                return False
            self.db.execute("INSERT INTO billing VALUES (?, ?, ?)", (evidence, attempt, amount))
            applied = self.db.execute("UPDATE attempt SET state = 'settled', charge = ? WHERE id = ?", (amount, attempt))
            return applied.rowcount == 1

    def save_page(self, cursor, next_cursor, records):
        payload = json.dumps(records, allow_nan=False)
        with self.transaction():
            previous = self.db.execute(
                "SELECT next_cursor, records FROM discovery_page WHERE cursor = ?", (cursor,)
            ).fetchone()
            if previous is not None:
                if tuple(previous) != (next_cursor, payload):
                    raise ValueError("Conflicting contents for the same discovery page")
                return
            if cursor != self.next_cursor():
                raise ValueError("Discovery page is out of order")
            self.db.execute("INSERT INTO discovery_page VALUES (?, ?, ?)", (cursor, next_cursor, payload))

    def next_cursor(self):
        latest = self.db.execute("SELECT next_cursor FROM discovery_page ORDER BY rowid DESC LIMIT 1").fetchone()
        return latest[0] if latest else "start"
