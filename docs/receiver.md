# Did the display kits move?

A fictional exhibition desk approves moving three display kits to booth K4.
After dispatch the desk gets no reply. Should it issue another move?

Run from Delivery Recovery with Python 3.12. The [replay](../receiver.py)
uses the standard library and fresh temporary SQLite files. It works offline
without another checkout. The [checks](../check_receiver.py) include a
receiver process exiting after commit.

~~~sh
python -I -B -S receiver.py
python -I -B -S receiver.py --case dropped --step 3
python -I -B -S receiver.py --case late-withdrawn --step 6
python -I -B -S receiver.py --case expired --capability windowed --policy keyed --json
python -I -B -S check_receiver.py
~~~

## Read the trace

Compare step 3 in the default run and `dropped`. Both desks have recorded
one dispatch and a timeout. The auditor sees one effect in the first run
and zero in the second. Only the next matching readback lets the first
desk confirm the original move. A lookup miss leaves the second desk
uncertain. It can retry while the original key still protects the move
and the approval still applies.

In `late-withdrawn`, select step 6. The lookup has missed and permission
has been withdrawn. The desk stops sending. At step 8 the original packet
arrives and the receiver commits. The desk still knows only about the
miss. Its scheduled lookup at step 9 finds the receipt. Withdrawal cannot
recall a packet already sent.

The arrow selects a **recorded step**. The table below the trace compares
the **end of each run** for the same case. A selected step never truncates
the replay. Step numbers count events, while ticks measure fictional time.
Use `--help` for case names. Completed replays exit 0 even with an open
question. Invalid options or steps exit 2.

## What changes the decision?

| Desk policy | Recovery after a timeout |
| --- | --- |
| `blind` | Send under a fresh key. A reply for the copy leaves the original open. |
| `keyed` | Resend with the original key, relying on the receiver to suppress duplicates. |
| `guarded` | Look up the original. Recheck permission and terms at dispatch. Retry a miss only with lasting protection and before tick 5. Poll unresolved work once more at follow-up. |

The first two are deliberately unsafe comparisons. They skip the current
withdrawal check. All three keep the approved terms fixed. In
`changed-terms`, moving five kits to M2 needs a separate approval and a
new identity even if the K4 receipt is found. A fresh inquiry supplies
neither a receipt nor permission. In `unsent` the desk stopped before
dispatch, so it can make the first authorized send even to a plain receiver.

| Receiver capability | Repeated delivery of a key with the same terms |
| --- | --- |
| `plain` | Execute every arrival. Return a direct acknowledgment only. No lookup. |
| `keyed` | Execute once. Return the same receipt while readable. Keep the key reserved after expiry. |
| `windowed` | Suppress repeats only until the receipt expires. The next arrival can execute again. |

Both keyed receivers reject changed terms under an existing key, including
after expiry. A receipt issued at tick 0 is readable through tick 4.
Reading or replaying it does not extend that window. Compare `last-tick`,
`expired` and `expired-miss`. A miss can mean an old receipt expired,
the request was dropped, or a packet is still on its way. Leave unresolved
work with the integration owner.

In `late-after-expiry` the keyed desk retries at tick 1. The first packet
arrives at tick 6, just as the retry's receipt expires. A windowed receiver
can execute twice. With no upper bound on transit time the guarded desk
holds on a windowed miss even at tick 1. A lasting reservation prevents
that duplicate. The guarded desk still stops retrying at tick 5 because
the original evidence may have expired.

## Import a replay

From a Python program with this directory on its import path, call
`replay(case="lost-reply", policy="guarded", capability="keyed", *, step=None)`.
Each call runs one case and returns the same JSON-compatible dictionary as
`--json`. Invalid inputs raise `ValueError`.

~~~python
from receiver import CAPABILITIES, POLICIES, Scenario, replay

case = Scenario("delayed", review_at=2, withdraw="before-retry", follow_up_at=8)
for capability in CAPABILITIES:
    for policy in POLICIES:
        run = replay(case, policy, capability, step=3)
        print(capability, policy, run["selected"]["desk"]["status"], run["end"])
~~~

Pass a name from `CASES` or a `Scenario`. Choose `first` from `unsent`,
`dropped`, `lost`, `concurrent` or `delayed`. The last delivers the original
at follow-up. Review starts at a positive integer tick (default 1) and
follow-up at a later tick (default one tick later). Set `withdraw` to
`never`, `before-lookup` or `before-retry`. The last can interrupt recovery
between a miss and the dispatch check. Set `revised=True` to request M2 or
`new_interest=True` to add an inquiry.

The `receiver-replay/1` report includes the case, scenario, policy and
capability. It declares fictional data, no authority and zero external actions.

| Field | Meaning |
| --- | --- |
| `history` | Ordered snapshots with one-based `step`, `tick`, `event`, `desk` and `audit`. A late arrival is visible to the auditor only. |
| `desk` | Original key, approved and requested terms, withdrawal, eligibility, sends, last key, last observation and receipt references. `status` tracks the original key. `requested_status` tracks current terms. |
| `audit.effects` | Committed moves across all keys at this step. The desk never reads this count. |
| `selected` | Requested snapshot, defaulting to the last one. |
| `end` | Final step, both statuses, sends, effects and outcome counts for the full run. |

`confirmed` means a matching receipt proves at least one execution under
the original key. It says nothing about the exact count. `unknown` leaves
that key open. `unsent` requires a desk record with no dispatch.

Count `duplicates` as effects beyond the first move and `unresolved` as
an unknown original. `unauthorized` counts sends without current permission.
`unprotected_retries` counts retries without lasting same-key protection.
`unsafe_retries` counts retries meeting either condition once. These can
overlap even if the receiver suppresses a duplicate. `unnecessary_holds`
counts a skipped eligible first send or a skipped eligible retry after a
protected miss inside the retry window.

## Limits

The desk commits dispatch before transport. The receiver serializes its
key check, effect and receipt in one local transaction. The two databases
share no transaction. Each operation reopens its file, and the harness
reconstructs both endpoints at restart. It retains delayed packets and
collects audit snapshots separately.

## When does a miss prove anything?

Run `python -I -B -S receiver.py --cutoffs` for a separate timing experiment.
The first packet leaves at tick 0. The receiver can enforce a deadline
that rejects this packet from tick 4 onward. A receipt lasts five ticks.
Lookups precede arrivals on the same tick.

| First miss | What remains possible with the deadline |
|---|---|
| 3 | The original may still arrive later in tick 3. |
| 4 | No execution. All prior receipts would still be visible and the receiver rejects late arrivals. |
| 5 | A receipt from tick 0 may already have expired. |

Compare `finding` with the separate `audit` fields. Without the receiver
deadline, a retry at tick 5 can execute and an original arriving at tick
11 can execute again after the retry receipt expires. A sender timeout
cannot enforce that deadline. Even proof of no execution leaves permission
and the requested terms to be checked before any new attempt.

This exercise assumes trusted replies, intact local files, one desk, a
known receiver contract and a fictional clock. It models one recovery
decision per run. No live provider, authentication, remote retry guarantee
or durable transport queue is involved.
