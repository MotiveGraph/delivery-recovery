"""Focused offline checks for the independent receiver and desk."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import receiver as r


def event(report, name):
    return next(row for row in report["history"] if row["event"] == name)


def desk_trace(report):
    return [(row["tick"], row["event"], row["desk"]) for row in report["history"]
            if row["event"] != "late arrival"]


class StorageTests(unittest.TestCase):
    def test_expiry_and_packet_cutoff(self):
        rows = r.cutoff_demo()
        self.assertEqual(len(rows), 24)
        for row in rows:
            effects = row["audit"]["effects"]
            if row["finding"] == "no execution":
                self.assertEqual((row["cutoff"], row["lookup"], effects), (4, 4, 0))
            if row["finding"] == "confirmed":
                self.assertEqual(effects, 1)
        at_four = [x for x in rows if x["cutoff"] == 4 and x["lookup"] == 4]
        self.assertEqual([x["finding"] for x in at_four],
                         ["confirmed", "confirmed", "no execution", "no execution"])
        for deadline, tick in [(4, 3), (4, 5), (None, 4), (None, 5)]:
            possible = {x["audit"]["effects"] for x in rows if x["cutoff"] == deadline
                        and x["lookup"] == tick and x["finding"] == "unknown"}
            self.assertEqual(possible, {0, 1})

    def test_delayed_original_can_outlive_retry_receipt(self):
        with TemporaryDirectory() as folder:
            for cutoff, expected in [(4, 1), (None, 2)]:
                path = Path(folder) / f"{expected}.db"
                window = r.Receiver.create(path, "windowed")
                self.assertIsNone(window.lookup(r.ORIGINAL, 5))
                window.submit(r.ORIGINAL, 5)
                r.Receiver(path).submit(r.ORIGINAL, 11, cutoff=cutoff)
                with r.transaction(path) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM effect").fetchone()[0], expected)

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.receiver = r.Receiver.create(self.root / "receiver.sqlite", "keyed")
        self.desk = r.Desk.create(self.root / "desk.sqlite")

    def test_receiver_process_dies_after_commit(self):
        self.desk.dispatch("guarded", "keyed", 0)
        script = """
import os, sys
from pathlib import Path
sys.path.insert(0, ".")
from receiver import Receiver, ORIGINAL
Receiver(Path(sys.argv[1])).submit(ORIGINAL, 0)
os._exit(17)
"""
        child = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", script, self.receiver.path],
                               cwd=ROOT, timeout=15)
        self.assertEqual(child.returncode, 17)
        desk = r.Desk(self.desk.path)
        self.assertEqual(desk.read().status, "unknown")
        desk.withdraw()
        receipt = r.Receiver(self.receiver.path).lookup(desk.read().original, 1)
        desk.observe(receipt, "match")
        self.assertEqual(desk.read().receipt, receipt.reference)
        self.assertEqual(desk.read().sends, 1)
        self.receiver.path.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            self.receiver.lookup(r.ORIGINAL, 2)
        self.assertFalse(self.receiver.path.exists())
        self.assertEqual(desk.read().status, "confirmed")

    def test_failure_inside_commit_rolls_back_both_rows(self):
        with r.transaction(self.receiver.path) as db:
            db.execute("""CREATE TRIGGER stop AFTER INSERT ON receipt
                          BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "interrupted"):
            self.receiver.submit(r.ORIGINAL, 0)
        with r.transaction(self.receiver.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM effect").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipt").fetchone(), (0,))
            db.execute("DROP TRIGGER stop")
        self.assertIsNotNone(self.receiver.submit(r.ORIGINAL, 1))

    def test_simultaneous_redelivery_and_key_conflict(self):
        left, right = r._deliver_twice(self.receiver, r.ORIGINAL)
        self.assertEqual(left, right)
        self.assertEqual(left, self.receiver.lookup(r.ORIGINAL, 1))
        wrong = r.Request(r.ORIGINAL.key, r.REVISION)
        for tick in (1, r.RETENTION):
            for operation in (self.receiver.lookup, self.receiver.submit):
                with self.assertRaisesRegex(ValueError, "different terms"):
                    operation(wrong, tick)
        with r.transaction(self.receiver.path) as db:
            self.assertEqual(db.execute("SELECT key, terms FROM effect").fetchall(), [r.ORIGINAL])
        self.assertIsNone(self.receiver.submit(r.ORIGINAL, r.RETENTION))

    def test_window_does_not_slide_on_replay(self):
        window = r.Receiver.create(self.root / "short.sqlite", "windowed")
        first = window.submit(r.ORIGINAL, 0)
        self.assertEqual(window.submit(r.ORIGINAL, r.RETENTION - 1), first)
        self.assertIsNone(window.lookup(r.ORIGINAL, r.RETENTION))
        with self.assertRaises(ValueError):
            window.submit(r.Request(r.ORIGINAL.key, r.REVISION), r.RETENTION)
        self.assertNotEqual(window.submit(r.ORIGINAL, r.RETENTION), first)

    def test_mismatched_receipts_and_retry_without_lookup(self):
        desk = self.desk
        request, _ = desk.dispatch("guarded", "keyed", 0)
        reply = self.receiver.submit(request, 0)
        for bad in (reply._replace(key="other"), reply._replace(terms=r.REVISION),
                    reply._replace(reference=""), ("forged",)):
            with self.assertRaises(ValueError):
                desk.observe(bad, "match")
        self.assertEqual(desk.read().status, "unknown")
        self.assertIsNone(desk.dispatch("guarded", "keyed", 1)[0])
        self.assertEqual(desk.read().sends, 1)


class ReplayTests(unittest.TestCase):
    def test_changed_terms_do_not_imply_a_receipt(self):
        for case, capability in [("changed-unsent", "keyed"), ("changed-terms", "plain")]:
            output = subprocess.check_output(
                [sys.executable, "-I", "-B", "-S", ROOT / "receiver.py",
                 "--case", case, "--capability", capability], cwd=ROOT, text=True, timeout=30)
            self.assertIn("original approval covers K4 only", output)
            self.assertNotIn("original receipt", output)

    def test_identical_knowledge_until_readback(self):
        dropped, lost = r.replay("dropped"), r.replay("lost-reply")
        self.assertEqual(desk_trace(dropped)[:4], desk_trace(lost)[:4])
        self.assertEqual([event(run, "timeout")["audit"]["effects"] for run in (dropped, lost)], [0, 1])
        self.assertEqual(event(dropped, "lookup")["desk"]["status"], "unknown")
        self.assertEqual(event(dropped, "retry")["desk"]["last_key"], r.ORIGINAL.key)
        self.assertEqual([run["end"]["sends"] for run in (dropped, lost)], [2, 1])
        self.assertEqual([run["end"]["effects"] for run in (dropped, lost)], [1, 1])
        for cap in r.CAPABILITIES:
            a, b = (r.replay(case, capability=cap) for case in ("expired", "expired-miss"))
            self.assertEqual(desk_trace(a), desk_trace(b))
            self.assertEqual(a["end"]["unresolved"], 1)
            self.assertEqual(b["end"]["sends"], 1)
        plain = [r.replay(case, capability="plain") for case in ("dropped", "lost-reply")]
        self.assertEqual(desk_trace(plain[0]), desk_trace(plain[1]))
        self.assertEqual([run["end"]["unresolved"] for run in plain], [1, 1])

    def test_delayed_delivery_is_not_a_new_dispatch(self):
        late = r.replay("late-withdrawn")
        missing = r.replay(r.Scenario("dropped", withdraw="before-lookup"))
        self.assertEqual(desk_trace(missing)[:-1], desk_trace(late)[:-1])
        self.assertEqual(event(late, "late arrival")["desk"], event(late, "withdrawn")["desk"])
        self.assertEqual(event(late, "late arrival")["audit"]["effects"], 1)
        self.assertEqual(late["end"]["sends"], 1)
        self.assertEqual(late["end"]["status"], "confirmed")
        self.assertEqual(missing["end"]["status"], "unknown")
        self.assertEqual(r.replay("new-interest")["end"], dict(missing["end"], step=missing["end"]["step"] + 1))
        self.assertEqual(r.replay("withdrawn")["end"]["status"], "confirmed")
        self.assertEqual(r.replay("withdrawn-at-retry")["end"]["sends"], 1)
        self.assertEqual(r.replay("withdrawn-at-retry", "keyed")["end"]["unauthorized"], 1)

    def test_definitely_unsent_and_new_terms(self):
        for cap in r.CAPABILITIES:
            result = r.replay("unsent", capability=cap)["end"]
            self.assertEqual((result["status"], result["effects"], result["sends"]), ("confirmed", 1, 1))
            self.assertEqual(result["unnecessary_holds"], 0)
        for case in ("changed-unsent", "withdrawn-unsent"):
            self.assertEqual(r.replay(case)["end"]["sends"], 0)
        revised = r.replay("changed-terms")["end"]
        self.assertEqual((revised["status"], revised["requested_status"]), ("confirmed", "needs approval"))
        for policy in r.POLICIES:
            self.assertEqual(r.replay(r.Scenario("dropped", revised=True), policy)["end"]["sends"], 1)

    def test_protection_and_retention(self):
        blind, keyed, guarded = [r.replay("lost-reply", p)["end"] for p in r.POLICIES]
        self.assertEqual((blind["duplicates"], blind["unresolved"]), (1, 1))
        self.assertEqual((keyed["duplicates"], keyed["sends"]), (0, 2))
        self.assertEqual((guarded["duplicates"], guarded["sends"]), (0, 1))
        self.assertEqual(r.replay("last-tick")["end"]["status"], "confirmed")
        self.assertEqual(r.replay("expired", "keyed", "windowed")["end"]["duplicates"], 1)
        self.assertEqual(r.replay("late-after-expiry", "keyed", "windowed")["end"]["duplicates"], 1)
        self.assertEqual(r.replay("late-after-expiry", "guarded", "windowed")["end"]["sends"], 1)
        self.assertEqual(r.replay("redelivery", capability="plain")["end"]["duplicates"], 1)
        self.assertEqual(r.replay("redelivery")["end"]["duplicates"], 0)

    def test_cli_selection_is_not_the_end(self):
        result = subprocess.run([sys.executable, "-I", "-B", "-S", ROOT / "receiver.py",
                                 "--step", "3", "--json"], cwd=ROOT, check=True,
                                capture_output=True, timeout=15)
        report = json.loads(result.stdout)
        self.assertEqual(report, r.replay(step=3))
        self.assertEqual(report["selected"]["desk"]["status"], "unknown")
        self.assertEqual(report["end"]["status"], "confirmed")
        for bad in (0, -1, 100, True):
            with self.assertRaises(ValueError):
                r.replay(step=bad)
        with self.assertRaises(ValueError):
            r.replay(r.Scenario("delayed", review_at=3, follow_up_at=2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
