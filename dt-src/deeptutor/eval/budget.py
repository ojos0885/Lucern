"""Reserve a ceiling before the model router dispatches each nightly request."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

DAILY_LIMIT = 2_000_000  # integer millionths of a US dollar


class EvaluationBudget:
    def __init__(self, ledger: Path, limit: int):
        if not 0 < limit <= DAILY_LIMIT:
            raise ValueError("The nightly budget must be positive and at most two dollars")
        self.path = ledger
        self.limit = limit
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS costs(day TEXT NOT NULL, ceiling INTEGER NOT NULL, settled INTEGER)"
            )

    def reserve(self, estimate: int):
        if estimate <= 0:
            raise ValueError("A priced request is required")
        day = datetime.now(timezone.utc).date().isoformat()
        with closing(sqlite3.connect(self.path, timeout=15)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            total = conn.execute(
                "SELECT coalesce(sum(coalesce(settled,ceiling)),0) FROM costs WHERE day=?", (day,)
            ).fetchone()[0]
            if total + estimate > self.limit:
                raise ValueError("Daily evaluation budget exhausted")
            return conn.execute("INSERT INTO costs VALUES(?,?,NULL)", (day, estimate)).lastrowid

    def settle(self, reservation: int, actual_upper: int):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            updated = conn.execute(
                "UPDATE costs SET settled=? WHERE rowid=? AND settled IS NULL AND ceiling>=?",
                (actual_upper, reservation, actual_upper),
            )
            if actual_upper < 0 or not updated.rowcount:
                raise ValueError("Usage fell outside the reserved bound")
