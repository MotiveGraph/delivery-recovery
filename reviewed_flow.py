"""Compile one reviewed fictional correction. Preview in RAM or resume a private run."""
import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import simulator
from motivegraph_ledger import provider
from motivegraph_ledger.graph import check, digest, dump

APPROVAL = ROOT.parent / "approval-graph"
SOURCE = APPROVAL / "examples" / "consent.json"
REVIEWED = "f7a43ac751e9a8e866da0750a81809152ebb97998da417c3f3ce8f09679ac8b8"
CASES = ("ordinary", "missing", "stale", "revoked", "retry", "exhausted",
         "interrupted", "uncertain", "revoked-after-effect")
PHASES = ("review", "prepare", "dispatch", "retry", "submit", "after-effect",
          "readback", "confirm", "escalate")
LEDGER, STORE = "workflow.sqlite", "effects.sqlite"
POLICY = "branch-controller"
OPS = "integration-owner"
LIMIT = 2


def local_file(path):
    check(path.resolve(strict=True) == path and path.is_file()
          and path.stat().st_nlink == 1, "SOURCE")
    return path


try:
    local_file(APPROVAL / "consent.py")
    sys.path.insert(1, str(APPROVAL))
    import consent
except (ImportError, OSError, ValueError, RuntimeError):
    if __name__ != "__main__":
        raise
    print(json.dumps(dict(state="invalid", reason="CHECK_SOURCES", next_owner=OPS, refused=True)))
    raise SystemExit(2)


def reviewed_packet():
    packet = consent.read(local_file(SOURCE))
    check(digest(packet) == REVIEWED, "REVIEW_CHANGED")
    return packet


@dataclass(frozen=True)
class Plan:
    case: str
    operation_key: str
    binding: str
    dispatch_faults: tuple[str, ...]
    readback_fault: str

    def snapshot(self, attempted=False):
        # Reload the reviewed snapshot at each gate, then apply denial-only fixtures.
        packet = reviewed_packet()
        current = packet["current"]
        if self.case == "missing":
            current["evidence"] = None
        if self.case == "stale":
            current["evidence"]["revision"] = "map-8"
        if self.case == "revoked" or (attempted and self.case == "revoked-after-effect"):
            current["revoked"] = True
        return packet


def compile_plan(case):
    check(type(case) is str and case in CASES, "CASE")
    packet = reviewed_packet()
    check(consent.decide(packet)["state"] == "SIMULATE", "REVIEW")
    req = packet["request"]
    key = "op-" + digest([req["scope"], req["task_key"], req["action"]])[:40]
    faults = {"retry": ("before-dispatch", "none"),
              "exhausted": ("before-dispatch", "before-dispatch"),
              "interrupted": ("before-effect", "none")}.get(case, ("none", "none"))
    poll = "unavailable" if case == "uncertain" else "none"
    binding = digest(["reviewed-flow/1", REVIEWED, case, faults, poll, LIMIT])
    return Plan(case, key, binding, faults, poll)


class Stopped(Exception):
    pass


class LocalProvider(provider.Provider):
    """Same provider transactions for an isolated in-memory preview and a private run."""
    def __init__(self, db, gate):
        self.db, self.gate = db, gate

    @contextmanager
    def transaction(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield self.db

    def submit(self, *args):
        self.gate("submit")  # The ledger has already claimed the attempt.
        super().submit(*args)
        self.gate("after-effect")

    def poll(self, *args, **kwargs):
        observation = super().poll(*args, **kwargs)
        self.gate("confirm")
        return observation


def initialize(db, effects, plan):
    pair = uuid4().hex
    effects.executescript(provider.SCHEMA + "CREATE TABLE pair(id TEXT PRIMARY KEY);")
    effects.execute("INSERT INTO pair VALUES(?)", (pair,))
    db.executescript(simulator.SCHEMA + """
        CREATE TABLE control(id TEXT PRIMARY KEY, scenario TEXT, binding TEXT,
                             dispatches INTEGER DEFAULT 0, halt TEXT, owner TEXT);
    """)
    db.execute("INSERT INTO control(id,scenario,binding) VALUES(?,?,?)", (pair, plan.case, plan.binding))


def drive(db, effects, plan, cancelled, pause_after):
    db.row_factory = sqlite3.Row
    control = db.execute("SELECT * FROM control").fetchone()
    check(control and control["binding"] == plan.binding and control["scenario"] == plan.case
          and effects.execute("SELECT id FROM pair").fetchall() == [(control["id"],)], "WRONG_RUN")
    count = control["dispatches"]
    check(type(count) is int and 0 <= count <= LIMIT, "COUNT")

    def gate(phase):
        if cancelled(phase):
            raise Stopped

    service = LocalProvider(effects, gate)

    def state():
        rows = db.execute("SELECT * FROM intent").fetchall()
        if not rows:
            check(count == 0, "LOST_INTENT")
            return "new"
        check(len(rows) == 1 and rows[0]["operation_key"] == plan.operation_key
              and rows[0]["attempt"] == "try-" + digest(plan.operation_key)[:40], "INTENT")
        return rows[0]["state"]

    def report(outcome, reason, owner=None):
        # Only evaluation reads provider counts. A count cannot authorize another submit.
        audit = service.audit(plan.operation_key)
        return dict(schema="reviewed-flow/1", fictional=True, authority="none", external_actions=0,
                    case=plan.case, operation_key=plan.operation_key, ledger=state(),
                    dispatches=count, attempts=audit["attempts"], effects=audit["effects"],
                    state=outcome, reason=reason, next_owner=owner, refused=outcome == "hold")

    def halt(reason, owner):
        db.rollback()
        db.execute("UPDATE control SET halt=?,owner=?", (reason, owner))
        return report("hold", reason, owner)

    if control["halt"]:
        return report("hold", control["halt"], control["owner"])
    try:
        while True:
            prior = state()
            if prior == "confirmed":
                return report("verified", "MATCHED_READBACK")
            if prior == "uncertain":
                gate("escalate")
                return halt("CHECK_PROVIDER", OPS)
            gate("review")
            packet = plan.snapshot(prior == "attempted")
            decision = consent.decide(packet)
            if decision["state"] != "SIMULATE":
                gate("escalate")
                return halt(decision["reason"], OPS if prior == "attempted" else POLICY)
            fault = "none"
            if prior in ("new", "proposed"):
                action = "prepare"
            elif prior == "prepared":
                if count == LIMIT:
                    gate("escalate")
                    return halt("RETRY_LIMIT", OPS)
                if count:
                    gate("retry")
                action, fault = "dispatch", plan.dispatch_faults[count]
                # Reserve before dispatch. Even a process exit consumes this slot.
                db.execute("UPDATE control SET dispatches=dispatches+1")
                count += 1
            else:
                check(prior == "attempted", "STATE")
                action, fault = "readback", plan.readback_fault
            gate(action)
            # Ignore the entire tool response. Only committed transitions authorize progress.
            simulator.advance(db, service, packet, decision, action, fault)
            db.rollback()
            current = state()
            if current == prior and not (action == "dispatch" and fault == "before-dispatch"):
                return halt("NO_PROGRESS", OPS)
            if action == pause_after and current in ("prepared", "attempted"):
                return report("paused", "CHECKPOINT", OPS)
    except Stopped:
        return halt("OPERATOR_STOP", OPS if state() in ("attempted", "uncertain") else POLICY)


def preview(case):
    plan = compile_plan(case)
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db, \
            closing(sqlite3.connect(":memory:", isolation_level=None)) as effects:
        initialize(db, effects, plan)
        return drive(db, effects, plan, lambda phase: False, None)


def run(folder, *, start=None, cancel_at=None, pause_after=None):
    check(cancel_at in (*PHASES, None) and pause_after in ("prepare", "dispatch", None), "OPTIONS")
    folder = Path(os.path.abspath(folder))
    check(not str(folder).startswith(("//", "\\\\")) and folder.resolve() == folder
          and not folder.is_relative_to(ROOT)
          and not any((p / ".git").exists() for p in (folder, *folder.parents)), "PRIVATE")
    if start is not None:
        plan = compile_plan(start)
        folder.mkdir(mode=0o700)
    else:
        check({p.name for p in folder.iterdir()} <= {LEDGER, STORE, "STOP"}, "CONTENTS")
        for name in (LEDGER, STORE):
            local_file(folder / name)

    def connect(name):
        mode = "rwc" if start is not None else "rw"
        return sqlite3.connect((folder / name).as_uri() + "?mode=" + mode, uri=True, isolation_level=None)

    def cancelled(phase):
        return phase == cancel_at or os.path.lexists(folder / "STOP")

    with closing(connect(LEDGER)) as db, closing(connect(STORE)) as effects:
        if start is not None:
            initialize(db, effects, plan)
        else:
            plan = compile_plan(db.execute("SELECT scenario FROM control").fetchone()[0])
        return drive(db, effects, plan, cancelled, pause_after)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--start", choices=CASES)
    mode.add_argument("--resume", action="store_true")
    parser.add_argument("--cancel-at", choices=PHASES)
    parser.add_argument("--pause-after", choices=("prepare", "dispatch"))
    args = parser.parse_args()
    try:
        result = run(args.folder, start=args.start, cancel_at=args.cancel_at, pause_after=args.pause_after)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, RuntimeError):
        print(json.dumps(dict(state="invalid", reason="CHECK_RUN", next_owner=OPS, refused=True)))
        return 2
    print(dump(result))
    return 0 if result["state"] == "verified" else 3


if __name__ == "__main__":
    raise SystemExit(main())
