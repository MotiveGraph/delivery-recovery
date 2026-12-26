"""Reconcile a reviewed CRM decision with a durable local provider simulator."""
import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3

from .graph import Blocked, check, digest, dump
from .provider import Provider


SCHEMA = """
CREATE TABLE IF NOT EXISTS delivery (
    event TEXT PRIMARY KEY, decision TEXT NOT NULL, payload TEXT NOT NULL,
    business_key TEXT UNIQUE NOT NULL, attempt TEXT UNIQUE NOT NULL,
    snapshot TEXT NOT NULL, revision INTEGER NOT NULL, reference TEXT NOT NULL,
    state TEXT NOT NULL, provider_receipt TEXT, reverses TEXT REFERENCES delivery(event),
    UNIQUE(snapshot,revision)
);
CREATE TABLE IF NOT EXISTS trail (
    seq INTEGER PRIMARY KEY, event TEXT NOT NULL REFERENCES delivery(event), state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resolution (
    seq INTEGER PRIMARY KEY, event TEXT NOT NULL REFERENCES delivery(event), basis TEXT NOT NULL, review TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS readback (
    seq INTEGER PRIMARY KEY, event TEXT NOT NULL REFERENCES delivery(event), answer TEXT NOT NULL,
    observed TEXT, receipt TEXT
);
CREATE VIEW IF NOT EXISTS open_duties AS
SELECT event,reference,state,json_extract(payload,'$.owner') AS owner,
       json_extract(payload,'$.due') AS due
FROM delivery WHERE state <> 'CONFIRMED';
"""
FAULTS = ("normal", "lost", "refuse", "unavailable", "conflict", "partial",
          "after-prepare", "after-dispatch", "after-submit")


def utc(raw):
    check(type(raw) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", raw),
          "UTC")
    return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ")


def validate(record):
    check(type(record) is dict and set(record) == set(
        "schema snapshot event reference owner due decision at reason effects authority".split())
          and record["schema"] == "operator-receipt/1" and record["authority"] == "none", "RECEIPT")
    for k in ("event", "owner"):
        check(type(record[k]) is str and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", record[k]), "KEY")
    check(re.fullmatch("[a-f0-9]{64}", record["snapshot"]) and
          re.fullmatch("deal-[a-f0-9]{16}", record["reference"]), "REFERENCE")
    utc(record["at"])
    utc(record["due"])
    check(record["decision"] in ("correct", "restore") and type(record["effects"]) is list
          and len(record["effects"]) == 1, "CORRECTION_REQUIRED")
    effect = record["effects"][0]
    check(type(effect) is dict and set(effect) == set(
        "schema event_id snapshot revision deal before after action recorded_at".split())
          and effect["schema"] == "correction-receipt/1" and effect["snapshot"] == record["snapshot"]
          and effect["deal"] == record["reference"] and effect["action"] == record["decision"]
          and effect["recorded_at"] == record["at"] and type(effect["revision"]) is int
          and 0 < effect["revision"] <= 2**53-1 and effect["before"] != effect["after"]
          and all(re.fullmatch("branch-[a-f0-9]{16}", effect[k]) for k in ("before", "after"))
          and re.fullmatch("edit-[a-f0-9]{40}-[0-9]+", effect["event_id"]), "EFFECT")
    return effect


def note(db, event, state, receipt=None):
    db.execute("UPDATE delivery SET state=?, provider_receipt=? WHERE event=?", (state, receipt, event))
    db.execute("INSERT INTO trail(event,state) VALUES(?,?)", (event, state))


def register(db, record):
    effect = validate(record)
    event, snapshot, ref = record["event"], record["snapshot"], record["reference"]
    prior = db.execute("SELECT decision FROM delivery WHERE event=?", (event,)).fetchone()
    if prior:
        check(prior[0] == digest(record), "CONFLICTING_DUPLICATE")
        return False
    previous = db.execute("SELECT event,revision,state,payload FROM delivery WHERE snapshot=? AND reference=? "
                          "ORDER BY revision DESC LIMIT 1", (snapshot, ref)).fetchone()
    reverses = None
    if previous:
        old = json.loads(previous[3])
        check(previous[2] == "CONFIRMED" and previous[1] < effect["revision"]
              and old["decision"] != record["decision"] and old["at"] <= record["at"]
              and old["effects"][0]["after"] == effect["before"]
              and old["effects"][0]["before"] == effect["after"], "PREDECESSOR")
        if record["decision"] == "restore":
            reverses = previous[0]
    else:
        check(record["decision"] == "correct", "ORPHAN_REVERSAL")
    business = "link-" + digest([snapshot, ref, effect["revision"]])[:36]
    attempt = "attempt-" + digest([snapshot, event])[:32]
    db.execute("INSERT INTO delivery VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (event, digest(record), dump(record), business, attempt, snapshot,
                effect["revision"], ref, "PREPARED", None, reverses))
    note(db, event, "PREPARED")
    return True


UNCERTAIN = {"STARTED", "DISPATCHED", "UNKNOWN"}


def guard(record, state):
    return digest(["delivery-review/1", digest(record), record["event"], record["effects"][0]["revision"], state])


def authorize(db, record, state, review):
    check(type(review) is dict and set(review) == {"schema", "event", "action", "basis", "reviewer", "at"}
          and review["schema"] == "delivery-resolution/1" and review["event"] == record["event"]
          and review["basis"] == guard(record, state) and utc(review["at"]) >= utc(record["at"])
          and type(review["reviewer"]) is str and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", review["reviewer"]),
          "CHANGED_RESOLUTION")
    check((state == "PREPARED" and review["action"] == "dispatch_prepared") or
          (state in UNCERTAIN and review["action"] == "fence_attempt"), "UNSAFE_RESOLUTION")
    db.execute("INSERT INTO resolution(event,basis,review) VALUES(?,?,?)",
               (record["event"], review["basis"], dump(review)))


def deliver(folder, record, fault="normal", resolution=None):
    """Reserve, claim once, then reconcile. A legacy STARTED row may already have left the process."""
    check(fault in FAULTS and (resolution is None or fault == "normal"), "FAULT")
    validate(record)
    event = record["event"]
    folder = Path(folder)
    folder.mkdir(exist_ok=True)
    ledger, service = folder / "delivery.sqlite", folder / "provider.sqlite"
    check(not ledger.is_symlink() and not service.is_symlink(), "LINKED_STORE")
    check(not ledger.exists() or service.is_file(), "MISSING_PROVIDER_STORE")
    check(resolution is None or ledger.is_file(), "UNKNOWN_RESERVATION")
    provider = Provider(folder)
    with closing(sqlite3.connect(ledger, timeout=10, isolation_level=None)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        if resolution is not None:
            check(db.execute("SELECT 1 FROM delivery WHERE event=?", (event,)).fetchone(), "UNKNOWN_RESERVATION")
        fresh = register(db, record)
        key, attempt, decision, state, ref, reverses = db.execute(
            "SELECT business_key,attempt,decision,state,provider_receipt,reverses FROM delivery WHERE event=?",
            (event,)).fetchone()
        check(decision == digest(record) and attempt == "attempt-" + digest([record["snapshot"], event])[:32]
              and key == "link-" + digest([record["snapshot"], record["reference"],
                                          record["effects"][0]["revision"]])[:36], "KEY_DRIFT")
        db.commit()
        submitted, fence = False, False
        if (fresh and fault != "after-prepare") or resolution is not None:
            # A stopped PREPARED worker can race a reviewer. Only the winner of
            # this transaction is permitted to cross the dispatch boundary.
            db.execute("BEGIN IMMEDIATE")
            state = db.execute("SELECT state FROM delivery WHERE event=?", (event,)).fetchone()[0]
            if resolution is not None:
                authorize(db, record, state, resolution)
                fence = resolution["action"] == "fence_attempt"
            if state == "PREPARED":
                check(provider.audit(key)["attempts"] == 0, "EXISTING_ATTEMPT")
                note(db, event, "DISPATCHED")
                state = "DISPATCHED"
                submitted = fault != "after-dispatch"
            db.commit()
        if submitted:
            provider.submit(key, attempt, decision, refuse=fault == "refuse")
        if fence:
            provider.fence(key, attempt, decision)
        if state in UNCERTAIN and fault not in {"after-dispatch", "after-submit"}:
            answer, observed, receipt = provider.poll(
                key, attempt, fault="unavailable" if fault == "lost" else
                fault if fault in ("unavailable", "partial", "conflict") else None)
            next_state = {"unknown": "UNKNOWN", "absent": "REFUSED", "present": "CONFIRMED"}[answer]
            if (answer == "present" and (observed != decision or not receipt)) or (
                    answer == "absent" and observed != decision):
                next_state = "DISPUTED"
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT state FROM delivery WHERE event=?", (event,)).fetchone()[0]
            if current in UNCERTAIN:
                db.execute("INSERT INTO readback(event,answer,observed,receipt) VALUES(?,?,?,?)",
                           (event, answer, observed, receipt))
                note(db, event, next_state, receipt if next_state == "CONFIRMED" else None)
            db.commit()
        state, ref = db.execute("SELECT state,provider_receipt FROM delivery WHERE event=?", (event,)).fetchone()
        audit = provider.audit(key)
        check(audit["effects"] <= 1 and audit["attempts"] <= 1, "DUPLICATE_EFFECT")
        if state == "CONFIRMED":
            check(audit["effects"] == 1 and audit["ref"] == ref, "RECEIPT_MISMATCH")
        return dict(schema="delivery-readback/1", event=event, reference=record["reference"],
                    snapshot=record["snapshot"], authority="none", external_actions=0,
                    state="REVIEW" if state == "CONFIRMED" else "HOLD", outcome=state,
                    submitted=submitted, local_effects=audit["effects"], polls=audit["polls"],
                    resolution_basis=guard(record, state) if state in UNCERTAIN | {"PREPARED"} else None,
                    provider_receipt=ref, reverses=reverses, owner=record["owner"], due=record["due"],
                    next={"CONFIRMED": "Compare the recorded effect with the next export.",
                          "REFUSED": "Stop this attempt. Reconcile the refusal with the steward.",
                          "DISPUTED": "Freeze the key and resolve conflicting evidence.",
                          "PREPARED": "Review the reservation and explicitly dispatch the prepared attempt.",
                          "DISPATCHED": "Poll the same attempt before any recovery decision.",
                          "STARTED": "Poll the legacy reservation. It may have been submitted.",
                          "UNKNOWN": "Read back the same event. Keep capacity reserved."}[state])


def close(folder, at):
    now = utc(at)
    path = (Path(folder) / "delivery.sqlite").resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        open_rows = [dict(event=e, reference=r, outcome=s, owner=o, due=d, late=utc(d) < now)
                     for e, r, s, o, d in db.execute("SELECT * FROM open_duties ORDER BY due,event")]
        confirmed, reversed_count = db.execute(
            "SELECT count(*), count(reverses) FROM delivery WHERE state='CONFIRMED'").fetchone()
    return dict(schema="handoff-close/1", state="HOLD" if open_rows else "REVIEW", open=open_rows,
                as_of=at, confirmed_events=confirmed, compensated=reversed_count,
                authority="none", external_actions=0)


def decode(pairs):
    check(len(dict(pairs)) == len(pairs), "DUPLICATE_KEY")
    return dict(pairs)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="Dedicated local rehearsal directory")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--receipt", type=Path)
    mode.add_argument("--close", metavar="UTC", help="Check outstanding duties at the current review clock")
    p.add_argument("--fault", choices=FAULTS, default="normal")
    p.add_argument("--resolve", type=Path, help="A reviewed delivery-resolution/1 for the same reservation.")
    args = p.parse_args()
    try:
        if args.close:
            check(not args.resolve and args.fault == "normal", "CLOSE_MODE")
            report = close(args.folder, args.close)
        else:
            check(args.receipt.stat().st_size <= 65536, "SIZE")
            raw = json.loads(args.receipt.read_text("utf-8-sig"), object_pairs_hook=decode)
            if raw.get("schema") == "decision-readback/1":
                raw = raw["receipt"]
            resolution = None
            if args.resolve:
                check(args.resolve.stat().st_size <= 8192, "SIZE")
                resolution = json.loads(args.resolve.read_text("utf-8-sig"), object_pairs_hook=decode)
                check(type(resolution) is dict, "RESOLUTION")
            report = deliver(args.folder, raw, args.fault, resolution)
        print(json.dumps(report, indent=2))
        return 3 if report["state"] == "HOLD" else 0
    except (ValueError, TypeError, OSError, KeyError, AttributeError, RecursionError, sqlite3.Error) as exc:
        print(json.dumps(dict(state="INVALID", issue=str(exc) if isinstance(exc, Blocked) else "CHECK_INPUT")))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
