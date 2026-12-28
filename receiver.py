"""Compare recovery policies against independent, fictional SQLite receivers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
from typing import NamedTuple


POLICIES = ("blind", "keyed", "guarded")
CAPABILITIES = ("plain", "keyed", "windowed")
RETENTION = 5  # Receipt issued at t is readable on [t, t + 5).


class Scenario(NamedTuple):
    first: str
    review_at: int = 1
    withdraw: str = "never"
    revised: bool = False
    follow_up_at: int | None = None
    new_interest: bool = False


CASES = {
    "lost-reply": Scenario("lost"),
    "dropped": Scenario("dropped"),
    "unsent": Scenario("unsent"),
    "withdrawn-unsent": Scenario("unsent", withdraw="before-retry"),
    "withdrawn": Scenario("lost", withdraw="before-lookup"),
    "withdrawn-at-retry": Scenario("dropped", withdraw="before-retry"),
    "late-withdrawn": Scenario("delayed", withdraw="before-lookup"),
    "new-interest": Scenario("dropped", withdraw="before-lookup", new_interest=True),
    "late": Scenario("delayed"),
    "redelivery": Scenario("concurrent"),
    "changed-terms": Scenario("lost", revised=True),
    "changed-unsent": Scenario("unsent", revised=True),
    "last-tick": Scenario("lost", RETENTION - 1),
    "expired": Scenario("lost", RETENTION),
    "expired-miss": Scenario("dropped", RETENTION),
    "late-after-expiry": Scenario("delayed", follow_up_at=1 + RETENTION),
}


class Request(NamedTuple):
    key: str
    terms: str


ORIGINAL = Request("move-38", "Move three display kits to booth K4")
REVISION = "Move five display kits to booth M2"


class Receipt(NamedTuple):
    key: str
    terms: str
    reference: str


@contextmanager
def transaction(path):
    """Reopen an existing file. A missing store must never become a fresh start."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


class Receiver:
    """The receiver knows nothing about approvals, the desk or transport faults."""

    def __init__(self, path):
        self.path = path

    @classmethod
    def create(cls, path, capability):
        if capability not in CAPABILITIES:
            raise ValueError("unknown receiver")
        path.touch(exist_ok=False)
        with transaction(path) as db:
            db.execute("CREATE TABLE config(capability TEXT)")
            db.execute("INSERT INTO config VALUES(?)", (capability,))
            db.execute("CREATE TABLE effect(id INTEGER PRIMARY KEY, key TEXT, terms TEXT, tick INTEGER)")
            db.execute("CREATE TABLE receipt(key TEXT PRIMARY KEY, terms TEXT, ref TEXT, expires INTEGER)")
        return cls(path)

    @staticmethod
    def _find(db, request, tick):
        row = db.execute("SELECT terms, ref, expires FROM receipt WHERE key=?", (request.key,)).fetchone()
        if row and row[0] != request.terms:
            raise ValueError("key belongs to different terms")
        if row and tick < row[2]:
            return Receipt(*request, row[1])
        return None

    def lookup(self, request, tick):
        with transaction(self.path) as db:
            return self._find(db, request, tick)

    def submit(self, request, tick, *, cutoff=None):
        with transaction(self.path) as db:
            if cutoff is not None:
                if type(cutoff) is not int or cutoff < 0:
                    raise ValueError("invalid packet cutoff")
                if tick >= cutoff:
                    return None
            capability, = db.execute("SELECT capability FROM config").fetchone()
            if capability != "plain":
                prior = self._find(db, request, tick)
                if prior:
                    return prior
                # A lasting reservation can outlive the readable receipt.
                if capability == "keyed" and db.execute(
                    "SELECT 1 FROM receipt WHERE key=?", (request.key,)
                ).fetchone():
                    return None
            seq = db.execute("INSERT INTO effect VALUES(NULL,?,?,?)", (*request, tick)).lastrowid
            ref = sha256(json.dumps([request, seq]).encode()).hexdigest()[:16]
            if capability != "plain":
                db.execute("INSERT OR REPLACE INTO receipt VALUES(?,?,?,?)",
                           (*request, ref, tick + RETENTION))
            return Receipt(*request, ref)


class Job(NamedTuple):
    key: str = ORIGINAL.key
    approved: str = ORIGINAL.terms
    requested: str = ORIGINAL.terms
    withdrawn: int = 0
    sends: int = 0
    last_key: str | None = None
    receipt: str | None = None
    other_receipt: str | None = None
    observation: str = "prepared"

    @property
    def eligible(self):
        return not self.withdrawn and self.requested == self.approved

    @property
    def status(self):
        if self.receipt is not None:
            return "confirmed"
        return "unknown" if self.sends else "unsent"

    @property
    def requested_status(self):
        return self.status if self.requested == self.approved else "needs approval"

    @property
    def original(self):
        return Request(self.key, self.approved)


class Desk:
    """Persist the exact approved job. Only a matching reply can confirm it."""

    def __init__(self, path):
        self.path = path

    @classmethod
    def create(cls, path):
        path.touch(exist_ok=False)
        with transaction(path) as db:
            db.execute("CREATE TABLE job(key TEXT, approved TEXT, requested TEXT, withdrawn INTEGER,"
                       " sends INTEGER, last_key TEXT, receipt TEXT, other_receipt TEXT, observation TEXT)")
            db.execute("INSERT INTO job VALUES(?,?,?,?,?,?,?,?,?)", Job())
        return cls(path)

    def read(self):
        with transaction(self.path) as db:
            return Job(*db.execute("SELECT * FROM job").fetchone())

    def withdraw(self):
        with transaction(self.path) as db:
            db.execute("UPDATE job SET withdrawn=1")

    def revise(self):
        with transaction(self.path) as db:
            db.execute("UPDATE job SET requested=?", (REVISION,))

    def observe(self, reply, source):
        with transaction(self.path) as db:
            job = Job(*db.execute("SELECT * FROM job").fetchone())
            if not job.sends or job.receipt is not None:
                raise ValueError("no outstanding delivery")
            if reply is None:
                db.execute("UPDATE job SET observation=?", (source,))
                return
            expected = job.last_key if source == "ack" else job.key
            if (not isinstance(reply, Receipt) or reply[:2] != (expected, job.approved)
                    or not isinstance(reply.reference, str) or not reply.reference.strip()):
                raise ValueError("receipt does not match the request")
            if expected == job.key:
                db.execute("UPDATE job SET receipt=?, observation=?", (reply.reference, source))
            else:
                db.execute("UPDATE job SET other_receipt=?, observation='other ack'", (reply.reference,))

    def dispatch(self, policy, capability, tick):
        """Commit the decision before transport. No receiver or scenario is available here."""
        if policy not in POLICIES or capability not in CAPABILITIES:
            raise ValueError("unknown policy or capability")
        with transaction(self.path) as db:
            job = Job(*db.execute("SELECT * FROM job").fetchone())
            if job.requested != job.approved:
                return None, "needs new approval"
            if job.receipt is not None:
                return None, "already confirmed"
            if policy == "guarded":
                if not job.eligible:
                    return None, "withdrawn"
                if job.sends:
                    if capability != "keyed":
                        return None, "no lasting protection"
                    if tick >= RETENTION:
                        return None, "past retry window"
                    if job.observation != "miss":
                        return None, "lookup required"
            key = job.key
            if policy == "blind" and job.sends:
                key = f"{key}-copy-{job.sends}"
            db.execute("UPDATE job SET sends=sends+1, last_key=?, observation='dispatched'", (key,))
            return Request(key, job.approved), "retry" if job.sends else "send"


def _deliver_twice(receiver, request):
    start = Barrier(2)

    def deliver(_):
        start.wait(timeout=10)
        return receiver.submit(request, 0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(deliver, range(2)))


def _run(root, scenario, policy, capability):
    desk = Desk.create(root / "desk.sqlite")
    receiver = Receiver.create(root / "receiver.sqlite", capability)
    history = []

    def record(tick, event):
        job = desk.read()
        with transaction(receiver.path) as db:
            effects, = db.execute("SELECT COUNT(*) FROM effect").fetchone()
        history.append(dict(step=len(history) + 1, tick=tick, event=event,
                            desk=dict(**job._asdict(), eligible=job.eligible, status=job.status,
                                      requested_status=job.requested_status),
                            audit=dict(effects=effects)))

    def lookup(tick):
        job = desk.read()
        if job.status != "unknown":
            return
        if capability == "plain":
            desk.observe(None, "unsupported")
        else:
            reply = receiver.lookup(job.original, tick)
            desk.observe(reply, "match" if reply else "miss")
        record(tick, "lookup")

    record(0, "prepare")
    if scenario.first != "unsent":
        request, _ = desk.dispatch(policy, capability, 0)
        record(0, "dispatch")
        if scenario.first == "lost":
            receiver.submit(request, 0)  # Drop the reply after commit.
        elif scenario.first == "concurrent":
            _deliver_twice(receiver, request)
        desk.observe(None, "timeout")
        record(0, "timeout")

    # Both endpoints reopen from disk. Only the transport retains any delayed packet.
    desk = Desk(desk.path)
    receiver = Receiver(receiver.path)
    now = scenario.review_at
    record(now, "restart")
    if scenario.withdraw == "before-lookup":
        desk.withdraw()
        record(now, "withdraw")
    if scenario.revised:
        desk.revise()
        record(now, "terms changed")
    if scenario.new_interest:
        record(now, "new inquiry")
    if policy == "guarded":
        lookup(now)
    if scenario.withdraw == "before-retry":
        desk.withdraw()
        record(now, "withdraw")

    before = desk.read()
    submission, decision = desk.dispatch(policy, capability, now)
    record(now, decision)
    if submission:
        reply = receiver.submit(submission, now)
        desk.observe(reply, "ack" if reply else "no receipt")
        record(now, "response")
    follow_up = scenario.follow_up_at or now + 1
    if scenario.first == "delayed":
        receiver.submit(request, follow_up)
        record(follow_up, "late arrival")
    # Poll open jobs on the same schedule, even when nothing arrived.
    if policy == "guarded":
        lookup(follow_up)

    effects = history[-1]["audit"]["effects"]
    retry = bool(submission and before.sends)
    unsafe = bool(submission and not before.eligible)
    unprotected = retry and (capability != "keyed" or submission.key != before.key)
    final = desk.read()
    progress_due = before.eligible and (not before.sends or (
        before.observation == "miss" and capability == "keyed" and now < RETENTION))
    end = dict(step=len(history), status=final.status, requested_status=final.requested_status, sends=final.sends,
               effects=effects, duplicates=max(0, effects - 1),
               unauthorized=int(unsafe), unprotected_retries=int(unprotected),
               unsafe_retries=int(retry and (unsafe or unprotected)),
               unresolved=int(final.status == "unknown"),
               unnecessary_holds=int(not submission and progress_due))
    return history, end


def replay(case="lost-reply", policy="guarded", capability="keyed", *, step=None):
    """Run a named case or Scenario in fresh temporary stores. Steps start at one."""
    scenario = CASES.get(case) if isinstance(case, str) else case
    if not isinstance(scenario, Scenario) or policy not in POLICIES or capability not in CAPABILITIES:
        raise ValueError("unknown case, policy or capability")
    if (scenario.first not in ("unsent", "lost", "dropped", "concurrent", "delayed")
            or scenario.withdraw not in ("never", "before-lookup", "before-retry")
            or type(scenario.revised) is not bool or type(scenario.new_interest) is not bool
            or type(scenario.review_at) is not int or not 1 <= scenario.review_at < 2**63 - RETENTION - 1
            or (scenario.follow_up_at is not None and (
                type(scenario.follow_up_at) is not int
                or not scenario.review_at < scenario.follow_up_at < 2**63 - RETENTION))):
        raise ValueError("invalid scenario or event order")
    with TemporaryDirectory() as tmp:
        history, end = _run(Path(tmp).resolve(), scenario, policy, capability)
    if step is None:
        step = len(history)
    if type(step) is not int or not 1 <= step <= len(history):
        raise ValueError(f"choose a step from 1 to {len(history)}")
    return dict(schema="receiver-replay/1", fictional=True, authority="none", external_actions=0,
                case=case if isinstance(case, str) else "custom", scenario=scenario._asdict(),
                policy=policy, capability=capability, history=history, selected=history[step - 1], end=end)


def cutoff_demo():
    """Explore a single dispatch from tick zero under a consistent receiver clock."""
    rows = []
    with TemporaryDirectory() as folder:
        for cutoff in (4, None):
            for lookup in (3, 4, 5):
                # Only the receiver's deadline and retention are known to the desk.
                proven = cutoff is not None and cutoff <= lookup < RETENTION
                for arrival in (0, 3, 11, None):
                    path = Path(folder) / f"case-{len(rows)}.db"
                    receiver = Receiver.create(path, "windowed")
                    if arrival is not None and arrival < lookup:
                        receiver.submit(ORIGINAL, arrival, cutoff=cutoff)
                    receiver = Receiver(path)
                    receipt = receiver.lookup(ORIGINAL, lookup)
                    finding = "confirmed" if receipt else "no execution" if proven else "unknown"
                    if arrival is not None and arrival >= lookup:
                        receiver.submit(ORIGINAL, arrival, cutoff=cutoff)
                    with transaction(path) as db:
                        effects, = db.execute("SELECT count(*) FROM effect").fetchone()
                    rows.append(dict(cutoff=cutoff, lookup=lookup, finding=finding,
                                     audit=dict(arrival=arrival, effects=effects)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="lost-reply")
    parser.add_argument("--policy", choices=POLICIES, default="guarded")
    parser.add_argument("--capability", choices=CAPABILITIES, default="keyed")
    parser.add_argument("--step", type=int)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--cutoffs", action="store_true", help="compare receiver deadlines and receipt expiry")
    args = parser.parse_args()
    if args.cutoffs:
        print(json.dumps(cutoff_demo(), indent=2))
        return
    try:
        report = replay(args.case, args.policy, args.capability, step=args.step)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, indent=2))
        return
    print(f"Fictional replay | {args.case} | {args.policy} desk | {args.capability} receiver")
    print("    Step Tick  Event                   Original   Evidence      Eligible   Audit effects")
    for row in report["history"]:
        job = row["desk"]
        mark = ">" if row == report["selected"] else " "
        print(f"{mark} {row['step']:5} {row['tick']:4}  {row['event']:<23} {job['status']:<10} "
              f"{job['observation']:<13} {'yes' if job['eligible'] else 'no':<10} {row['audit']['effects']}")
    print(f"> Selected step {report['selected']['step']} | End of run at step {report['end']['step']}")
    if report["scenario"]["revised"]:
        print("The original approval covers K4 only. The M2 request needs new approval.")
    print("\nEnd of each run")
    print("Receiver   Desk policy   Original    Sends  Effects  Duplicates  Unauthorized  Unprotected")
    for capability in CAPABILITIES:
        for policy in POLICIES:
            if policy == args.policy and capability == args.capability:
                end = report["end"]
            else:
                end = replay(args.case, policy, capability)["end"]
            print(f"{capability:<10} {policy:<12}  {end['status']:<10} {end['sends']:6} {end['effects']:8} "
                  f"{end['duplicates']:11} {end['unauthorized']:13} {end['unprotected_retries']:12}")


if __name__ == "__main__":
    main()
