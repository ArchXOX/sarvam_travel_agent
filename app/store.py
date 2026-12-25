"""Usage limits and the run log, kept in one small SQLite file."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))


class LimitReached(Exception):
    pass


class Store:
    def __init__(self, data_dir: str, salt: str):
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        self.path, self.salt = str(Path(data_dir) / "app.db"), salt
        with closing(self._open()) as db:
            db.execute("CREATE TABLE IF NOT EXISTS usage (day TEXT, who TEXT, kind TEXT, count INTEGER,"
                       " PRIMARY KEY (day, who, kind))")
            db.execute("CREATE TABLE IF NOT EXISTS runs (at TEXT, version TEXT, origin TEXT, destination TEXT,"
                       " language TEXT, days INTEGER, ok INTEGER, ms INTEGER, retries INTEGER, errors TEXT)")

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    def _today(self) -> str:
        return datetime.now(IST).date().isoformat()

    def visitor(self, address: str) -> str:
        """A scrambled id that changes every day, so the real address is never stored."""
        return hashlib.sha256(f"{self.salt}|{self._today()}|{address}".encode()).hexdigest()[:16]

    def take(self, address: str, kind: str, per_visitor: int, per_day: int) -> None:
        """Count one use, or raise LimitReached. The lock stops two requests passing at once."""
        day, who = self._today(), self.visitor(address)
        with closing(self._open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM usage WHERE day < ?", (day,))

                def used(name):
                    row = db.execute("SELECT count FROM usage WHERE day=? AND who=? AND kind=?",
                                     (day, name, kind)).fetchone()
                    return row[0] if row else 0
                if used(who) >= per_visitor:
                    raise LimitReached("You have reached today's limit. Please come back tomorrow.")
                if used("everyone") >= per_day:
                    raise LimitReached("The app has reached its limit for today. Please come back tomorrow.")
                for name in (who, "everyone"):
                    db.execute("INSERT INTO usage VALUES (?,?,?,1) ON CONFLICT(day,who,kind)"
                               " DO UPDATE SET count=count+1", (day, name, kind))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def give_back(self, address: str, kind: str) -> None:
        """A failed trip should not use up the visitor's allowance. The daily total still counts it."""
        with closing(self._open()) as db:
            db.execute("UPDATE usage SET count=count-1 WHERE day=? AND who=? AND kind=? AND count>0",
                       (self._today(), self.visitor(address), kind))

    def log(self, version, trip, ok: bool, ms: int, stats) -> dict:
        row = {"at": datetime.now(IST).isoformat(timespec="seconds"), "version": version, "origin": trip.city,
               "destination": trip.destination, "language": trip.language, "days": trip.days, "ok": int(ok),
               "ms": ms, "retries": stats.retries, "errors": json.dumps(stats.errors)}
        with closing(self._open()) as db:
            db.execute("INSERT INTO runs VALUES (:at,:version,:origin,:destination,:language,:days,:ok,:ms,"
                       ":retries,:errors)", row)
        return row
