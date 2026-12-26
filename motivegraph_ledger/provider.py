"""Deterministic local provider. No app connection, callbacks or network code."""
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3

from .graph import check, digest, name


SCHEMA = """
CREATE TABLE IF NOT EXISTS effect(
 unit TEXT PRIMARY KEY, attempt TEXT NOT NULL UNIQUE, decision TEXT NOT NULL,
 receipt TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS refused(
 attempt TEXT PRIMARY KEY, unit TEXT NOT NULL, decision TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS visit(
 seq INTEGER PRIMARY KEY, unit TEXT NOT NULL, attempt TEXT NOT NULL, operation TEXT NOT NULL);
"""


class Provider:
    """Refusal is final per attempt. Acceptance is unique per business key."""
    def __init__(self, folder):
        self.path = Path(folder) / "provider.sqlite"
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def submit(self, unit, attempt, decision, *, refuse=False):
        """Return a receipt or definitive nonacceptance. Never change a previous answer."""
        name(unit), name(attempt)
        check(type(decision) is str and re.fullmatch("[a-f0-9]{64}", decision), "DECISION")
        with self.transaction() as db:
            db.execute("INSERT INTO visit VALUES(NULL,?,?,'submit')", (unit, attempt))
            old = db.execute("SELECT unit,decision FROM refused WHERE attempt=?", (attempt,)).fetchone()
            if old:
                check(old == (unit, decision), "CHANGED")
                return None
            prior = db.execute("SELECT unit,decision,receipt FROM effect WHERE unit=? OR attempt=?",
                               (unit, attempt)).fetchall()
            if prior:
                check(len(prior) == 1 and prior[0][:2] == (unit, decision), "CHANGED")
                return prior[0][2]
            if refuse:
                db.execute("INSERT INTO refused VALUES(?,?,?)", (attempt, unit, decision))
                return None
            ref = "sim-" + digest([unit, attempt, decision])[:20]
            db.execute("INSERT INTO effect VALUES(?,?,?,?)", (unit, attempt, decision, ref))
            return ref

    def fence(self, unit, attempt, decision):
        """Atomically refuse this attempt if it never landed. A late submit must see that refusal."""
        name(unit), name(attempt)
        check(type(decision) is str and re.fullmatch("[a-f0-9]{64}", decision), "DECISION")
        with self.transaction() as db:
            row = db.execute("SELECT unit,attempt,decision FROM effect WHERE unit=? OR attempt=?",
                             (unit, attempt)).fetchall()
            refusal = db.execute("SELECT unit,decision FROM refused WHERE attempt=?", (attempt,)).fetchone()
            if row:
                check(row == [(unit, attempt, decision)] and not refusal, "CONFLICTING_PROVIDER_EVIDENCE")
            elif refusal:
                check(refusal == (unit, decision), "CONFLICTING_REFUSAL")
            else:
                db.execute("INSERT INTO refused VALUES(?,?,?)", (attempt, unit, decision))
            db.execute("INSERT INTO visit VALUES(NULL,?,?,'fence')", (unit, attempt))

    def poll(self, unit, attempt, *, fault=None):
        """A missing row, unavailable reader or incomplete reference cannot prove absence."""
        name(unit), name(attempt)
        check(fault in (None, "unavailable", "conflict", "partial"), "FAULT")
        with self.transaction() as db:
            db.execute("INSERT INTO visit VALUES(NULL,?,?,'poll')", (unit, attempt))
            if fault == "unavailable":
                return "unknown", None, None
            row = db.execute("SELECT attempt,decision,receipt FROM effect WHERE unit=?", (unit,)).fetchone()
            if row:
                if (fault == "partial" or row[0] != attempt or
                        row[2] != "sim-" + digest([unit, attempt, row[1]])[:20]):
                    return "unknown", None, None
                observed = digest("disputed") if fault == "conflict" else row[1]
                return "present", observed, row[2]
            refused = db.execute("SELECT decision FROM refused WHERE unit=? AND attempt=?", (unit, attempt)).fetchone()
            if refused:
                return "absent", refused[0], None
            return "unknown", None, None

    def audit(self, unit):
        name(unit)
        with self.transaction() as db:
            counters = dict(db.execute("SELECT operation,COUNT(*) FROM visit "
                                       "WHERE unit=? GROUP BY operation", (unit,)))
            rows = db.execute("SELECT receipt FROM effect WHERE unit=?", (unit,)).fetchall()
            return {"attempts": counters.get("submit", 0), "polls": counters.get("poll", 0),
                    "effects": len(rows), "ref": rows[0][0] if rows else None}
