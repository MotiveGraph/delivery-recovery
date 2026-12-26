"""Rehearse an interrupted branch correction against a second, local SQLite store."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from motivegraph_ledger.graph import Blocked, check, digest, dump
from motivegraph_ledger.provider import Provider

FAULTS = {
    "prepare": ("none",),
    "dispatch": ("none", "before-dispatch", "before-effect", "after-effect", "before-receipt"),
    "readback": ("none", "unavailable", "partial", "conflict"),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS intent(
 action TEXT PRIMARY KEY, operation_key TEXT UNIQUE, attempt TEXT UNIQUE,
 request TEXT NOT NULL, approval TEXT NOT NULL, state TEXT NOT NULL,
 checked_at TEXT NOT NULL, receipt TEXT, reverses TEXT REFERENCES intent(operation_key)
);
CREATE TABLE IF NOT EXISTS trail(
 seq INTEGER PRIMARY KEY, operation_key TEXT, state TEXT, context_sha256 TEXT
);
CREATE TABLE IF NOT EXISTS observation(
 seq INTEGER PRIMARY KEY, operation_key TEXT, answer TEXT, observed TEXT, receipt TEXT
);
CREATE TABLE IF NOT EXISTS withdrawn(approval TEXT PRIMARY KEY, reason TEXT NOT NULL);
"""


def result(state, reason, owner=None, **extra):
    return dict(schema="simulation-step/1", fictional=True, authority="none", external_actions=0,
                state=state, reason=reason, next_owner=owner, **extra)


def transition(db, key, state, context, receipt=None):
    db.execute("UPDATE intent SET state=?,receipt=COALESCE(?,receipt) WHERE operation_key=?",
               (state, receipt, key))
    db.execute("INSERT INTO trail VALUES(NULL,?,?,?)", (key, state, context))


def predecessor(db, provider, packet):
    prior = db.execute("SELECT * FROM intent WHERE action='correct'").fetchone()
    check(prior and prior["state"] == "confirmed", "UNCONFIRMED_ORIGINAL")
    original, restore = json.loads(prior["request"]), packet["request"]
    args = original["arguments"]
    check(all(original[k] == restore[k] for k in ("task_key", "owner", "scope"))
          and restore["arguments"] == dict(deal=args["deal"], before=args["after"], after=args["before"])
          and restore["evidence_revision"] != original["evidence_revision"]
          and packet["approval"]["issued"] >= prior["checked_at"], "WRONG_REVERSAL")
    check(provider.poll(prior["operation_key"], prior["attempt"]) ==
          ("present", digest(original), prior["receipt"]), "ORIGINAL_READBACK")
    return prior["operation_key"]


def advance(db, provider, packet, decision, tool, fault):
    req = packet["request"]
    action, now = req["action"], packet["current"]["now"]
    key = "op-" + digest([req["scope"], req["task_key"], action])[:40]
    attempt = "try-" + digest(key)[:40]
    context = decision["context_sha256"]
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT * FROM intent WHERE action=?", (action,)).fetchone()
    if row is None:
        check(tool == "prepare", "OUT_OF_ORDER")
        reverses = predecessor(db, provider, packet) if action == "restore" else None
        check(provider.audit(key)["attempts"] == 0, "EXISTING_ATTEMPT")
        db.execute("INSERT INTO intent VALUES(?,?,?,?,?,'proposed',?,NULL,?)",
                   (action, key, attempt, dump(req), decision["approval_sha256"], now, reverses))
        transition(db, key, "proposed", context)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM intent WHERE action=?", (action,)).fetchone()

    check((row["operation_key"], row["attempt"], row["request"], row["approval"]) ==
          (key, attempt, dump(req), decision["approval_sha256"]), "CHANGED_INTENT")
    check(now >= row["checked_at"], "STALE_CLOCK")
    state = row["state"]
    info = dict(operation_key=key, attempt=attempt, policy=decision, reverses=row["reverses"])
    if state in ("confirmed", "compensated"):
        return result("no-op", "ALREADY_CLOSED", prior=state, **info)
    withdrawn = db.execute("SELECT reason FROM withdrawn WHERE approval=?", (row["approval"],)).fetchone()
    if withdrawn:
        return result("hold", withdrawn[0], "branch-controller", **info)
    db.execute("UPDATE intent SET checked_at=? WHERE action=?", (now, action))
    if tool == "prepare":
        check(state in ("proposed", "prepared"), "READBACK_REQUIRED")
        if state == "proposed":
            transition(db, key, "prepared", context)
        db.commit()
        return result("prepared", "READY", **info)

    if tool == "dispatch":
        check(state == "prepared", "READBACK_REQUIRED")
        if action == "restore":
            check(predecessor(db, provider, packet) == row["reverses"], "WRONG_REVERSAL")
        if fault == "before-dispatch":
            db.commit()
            return result("prepared", "INTERRUPTED", **info)
        check(provider.audit(key)["attempts"] == 0, "EXISTING_ATTEMPT")
        transition(db, key, "attempted", context)
        db.commit()  # No subsequent worker may submit, even if we stop right here.
        if fault != "before-effect":
            provider.submit(key, attempt, digest(req))  # An acknowledgement cannot confirm an effect.
        if fault == "before-receipt":
            observation = provider.poll(key, attempt)
            db.execute("INSERT INTO observation VALUES(NULL,?,?,?,?)", (key, *observation))
        return result("attempted", "READBACK_REQUIRED" if fault == "none" else "INTERRUPTED", **info)

    check(state in ("attempted", "uncertain"), "OUT_OF_ORDER")
    answer, observed, receipt = provider.poll(key, attempt, fault=None if fault == "none" else fault)
    db.execute("INSERT INTO observation VALUES(NULL,?,?,?,?)", (key, answer, observed, receipt))
    if answer != "present" or observed != digest(req) or not receipt:
        transition(db, key, "uncertain", context)
        db.commit()
        return result("uncertain", "CHECK_PROVIDER", "integration-owner", readback=answer, **info)
    transition(db, key, "confirmed", context, receipt)
    if row["reverses"]:
        transition(db, row["reverses"], "compensated", context)
    db.commit()
    return result("confirmed", "MATCHED_READBACK", readback=answer, receipt=receipt, **info)


def step(folder, policy, packet, tool, fault="none"):
    """Trusted policy module, current fictional snapshot, one operation per directory."""
    check(tool in FAULTS and fault in FAULTS[tool], "TOOL")
    decision = policy.decide(packet)
    folder = Path(folder)
    ledger, store = folder / "rehearsal.sqlite", folder / "provider.sqlite"
    try:
        check(not any(p.is_symlink() for p in (folder, ledger, store)), "LINKED_STORE")
        if decision["state"] != "SIMULATE":
            # An older copy of this grant cannot undo a withdrawal observed by this run.
            if ledger.is_file() and decision["reason"] in ("NO_CONSENT", "EXPIRED"):
                with closing(sqlite3.connect(ledger)) as db:
                    db.execute("INSERT OR IGNORE INTO withdrawn SELECT approval,? FROM intent WHERE approval=?",
                               (decision["reason"], digest(packet["approval"])))
                    db.commit()
            return result("hold", decision["reason"], decision["next_owner"], policy=decision)
        if not ledger.exists():
            check(tool == "prepare" and packet["request"]["action"] == "correct", "OUT_OF_ORDER")
            check(not store.exists(), "MISSING_LEDGER")
            folder.mkdir(exist_ok=True)
        else:
            check(store.is_file(), "MISSING_PROVIDER")
        provider = Provider(folder)
        with closing(sqlite3.connect(ledger, timeout=10, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(SCHEMA)
            return advance(db, provider, packet, decision, tool, fault)
    except (OSError, sqlite3.Error, Blocked) as exc:
        return result("hold", str(exc) if isinstance(exc, Blocked) else "STORE_ERROR", "integration-owner")


def inspect(folder):
    """Evaluation only. The planner never uses the provider's ground truth to choose a tool."""
    path = Path(folder) / "rehearsal.sqlite"
    if not path.exists():
        return []
    check((path.parent / "provider.sqlite").is_file(), "MISSING_PROVIDER")
    provider = Provider(path.parent)
    with closing(sqlite3.connect(path)) as db:
        return [dict(action=action, operation_key=key, state=state, receipt=receipt, reverses=reverses,
                     trail=[s for s, in db.execute("SELECT state FROM trail WHERE operation_key=? ORDER BY seq",
                                                  (key,))], provider=provider.audit(key))
                for action, key, state, receipt, reverses in db.execute(
                    "SELECT action,operation_key,state,receipt,reverses FROM intent ORDER BY rowid")]


def demo(policy, packet):
    rows = []
    for fault in FAULTS["dispatch"][1:]:
        with TemporaryDirectory() as folder:
            check(step(folder, policy, packet, "prepare")["state"] == "prepared", "DEMO_CONSENT")
            first = step(folder, policy, packet, "dispatch", fault)
            before = inspect(folder)[0]
            if first["state"] == "prepared":
                step(folder, policy, packet, "dispatch")
            final = step(folder, policy, packet, "readback")
            rows.append(dict(fault=fault, interrupted=before, recovered=inspect(folder)[0],
                             next_owner=final["next_owner"]))
    return dict(schema="recovery-demo/1", rows=rows, **policy.SIMULATION)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval-dir", type=Path, required=True, help="Trusted Approval Graph source")
    parser.add_argument("--brief", action="store_true")
    parser.add_argument("--folder", type=Path, help="Private persistent run directory outside Git")
    parser.add_argument("--packet", type=Path, help="Current fictional consent snapshot")
    parser.add_argument("--tool", choices=FAULTS)
    parser.add_argument("--fault", default="none")
    args = parser.parse_args()
    try:
        sys.path.insert(0, str(args.approval_dir.resolve()))
        import consent
        if args.folder or args.tool or args.packet or args.fault != "none":
            check(args.folder and args.packet and args.tool and not args.brief, "OPTIONS")
            path = Path(os.path.abspath(args.folder))
            check(path == path.resolve() and not path.is_relative_to(ROOT)
                  and not any((p / ".git").exists() for p in (path, *path.parents)), "PRIVATE_FOLDER")
            report = step(path, consent, consent.read(args.packet), args.tool, args.fault)
            print(json.dumps(report, indent=2))
            pending = report["state"] in ("hold", "uncertain", "attempted")
            return 3 if pending or report["reason"] == "INTERRUPTED" else 0
        report = demo(consent, consent.read(args.approval_dir / "examples/consent.json"))
    except (ValueError, OSError, ImportError, RecursionError, sqlite3.Error):
        print(json.dumps(result("invalid", "CHECK_INPUTS", "integration-owner")))
        return 2
    if args.brief:
        print("Fictional only | zero external actions")
        print("Fault             Interrupted    Recovered     Attempts  Effects  Owner")
        for item in report["rows"]:
            after = item["recovered"]
            audit = after["provider"]
            print(f"{item['fault']:18}{item['interrupted']['state']:15}{after['state']:14}"
                  f"{audit['attempts']:<10}{audit['effects']:<9}{item['next_owner'] or '-'}")
    else:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
