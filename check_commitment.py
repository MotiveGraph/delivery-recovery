"""Replay a fictional move across the packet cutoff and receipt expiry.

Run offline with python -I -B -S check_commitment.py. Only the original
packet has a tick-4 deadline. A retry needs its own dispatch decision.
"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import receiver as r


CUTOFF = 4


def recover(root, capability, tick):
    """Reopen both stores. Only the lookup and desk state inform dispatch."""
    desk = r.Desk(root / "desk.sqlite")
    receiver = r.Receiver(root / "receiver.sqlite")
    job = desk.read()
    if job.status == "unknown":
        receipt = receiver.lookup(job.original, tick)
        desk.observe(receipt, "match" if receipt else "miss")
    request, reason = desk.dispatch("guarded", capability, tick)
    if request:
        desk.observe(receiver.submit(request, tick), "ack")
    return desk.read(), reason


def effects(root):
    with r.transaction(root / "receiver.sqlite") as db:
        return db.execute("SELECT key, terms, tick FROM effect ORDER BY id").fetchall()


class CommitmentTests(unittest.TestCase):
    def start(self, capability):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        desk = r.Desk.create(root / "desk.sqlite")
        receiver = r.Receiver.create(root / "receiver.sqlite", capability)
        self.assertEqual(desk.dispatch("guarded", capability, 0), (r.ORIGINAL, "send"))
        desk.observe(None, "timeout")
        return root, receiver

    def test_miss_proves_nonexecution_only_between_cutoff_and_expiry(self):
        rows = r.cutoff_demo()
        for cutoff in (CUTOFF, None):
            for tick in (3, 4, 5):
                misses = [row for row in rows if row["cutoff"] == cutoff
                          and row["lookup"] == tick and row["finding"] != "confirmed"]
                proven = cutoff == tick == CUTOFF
                self.assertEqual({row["finding"] for row in misses},
                                 {"no execution"} if proven else {"unknown"})
                self.assertEqual({row["audit"]["effects"] for row in misses},
                                 {0} if proven else {0, 1})

    def test_hold_before_cutoff_then_record_late_receipt_without_resending(self):
        root, receiver = self.start("windowed")
        held, reason = recover(root, "windowed", 2)
        self.assertEqual((held.status, held.sends, reason), ("unknown", 1, "no lasting protection"))
        self.assertEqual(recover(root, "windowed", 3), (held, reason))
        self.assertEqual(effects(root), [])
        # The packet arrives after lookup on the last allowed tick. Lose its reply.
        receipt = receiver.submit(r.ORIGINAL, 3, cutoff=CUTOFF)
        recorded, _ = recover(root, "windowed", CUTOFF)
        self.assertEqual(recorded.status, "confirmed")
        self.assertEqual((recorded.receipt, recorded.sends), (receipt.reference, 1))
        self.assertEqual(recover(root, "windowed", 11), (recorded, "already confirmed"))
        self.assertEqual(effects(root), [(*r.ORIGINAL, 3)])

    def test_safe_retry_at_cutoff_survives_redelivery_and_restart(self):
        root, receiver = self.start("keyed")
        self.assertIsNone(receiver.submit(r.ORIGINAL, CUTOFF, cutoff=CUTOFF))
        self.assertEqual(effects(root), [])
        retried, reason = recover(root, "keyed", CUTOFF)
        self.assertEqual((reason, retried.sends, retried.last_key), ("retry", 2, r.ORIGINAL.key))
        self.assertEqual(retried.status, "confirmed")
        self.assertEqual(effects(root), [(*r.ORIGINAL, CUTOFF)])
        self.assertEqual(receiver.submit(r.ORIGINAL, 5).reference, retried.receipt)
        # After receipt expiry the lasting key still protects the retry packet.
        self.assertIsNone(receiver.submit(r.ORIGINAL, 11))
        self.assertEqual(recover(root, "keyed", 11), (retried, "already confirmed"))
        self.assertEqual(effects(root), [(*r.ORIGINAL, CUTOFF)])

    def test_expired_receipt_and_dropped_packet_look_identical(self):
        observations = []
        for delivered in (False, True):
            root, receiver = self.start("keyed")
            if delivered:
                receiver.submit(r.ORIGINAL, 0, cutoff=CUTOFF)
            held, reason = recover(root, "keyed", 5)
            self.assertEqual((held.status, held.sends, reason), ("unknown", 1, "past retry window"))
            self.assertEqual(recover(root, "keyed", 11), (held, reason))
            self.assertEqual(effects(root), [(*r.ORIGINAL, 0)] if delivered else [])
            observations.append(held)
        self.assertEqual(*observations)


if __name__ == "__main__":
    unittest.main(verbosity=2)
