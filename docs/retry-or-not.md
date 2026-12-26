# Retry or Not?

**A timeout leaves two possibilities.** The provider may have missed the request, or it may have recorded the correction and lost the reply. A second event ID could apply the change twice.

[Delivery Recovery](../README.md) · [Journal replay](replay.md) · [Use a correction receipt](bring-your-data.md)

## Rehearse the timeout

Run the following from the repository root with Python 3.12.

~~~sh
python -I -B -S handoff.py --example
~~~

The [fictional decision](example-decision.json) returns `REVIEW` with exit code 0. The first reply is `UNKNOWN`. A lookup of the same event returns `CONFIRMED`. The journal shows one simulated effect, no resubmission and the original deadline.

## Decide what the operator can do next

| Evidence available | Next action | Keep with the case |
| --- | --- | --- |
| A matching receipt confirms the original effect | Reconcile the journal and stop retrying | Original event ID, effect reference and lookup time |
| A lookup is missing or still inconclusive | Keep delivery unresolved and assign a reviewer | Last known state, owner and original deadline |
| The provider cannot look up the original event | Escalate for a separate reconciliation | Original request and provider contract |
| The receipt points to a different payload or target | Hold the case for investigation | Both versions and their source records |

A missing lookup can reflect a delay. Before any controlled retry, establish what the provider guarantees for a repeated request, how long it remembers the key and whether the target and payload are unchanged. Carry the same business obligation forward.

## Prove the limit of the rehearsal

Compare the [complete correction](../examples/correction.json) with the [invalid decision](changed-decision.json). The incomplete case cannot support a recovery decision. Starting another local run creates a fresh simulation. It tells you nothing about the state of a live provider.

Use the [operator guide](operator-guide.md) to document the evidence required for a real reconciliation.

## Recover a stopped worker

Choose fresh private folders. These commands use the same fictional receipt in three independent rehearsals. HOLD returns 3. Read the JSON before moving to the next command.

**The worker stopped after saving the request.** The first run commits PREPARED. Running the ordinary command again keeps the reservation on hold. A reviewer can permit exactly one local dispatch of this event.

```sh
python -I -B -S review.py ../prepared --receipt examples/correction.json --fault after-prepare
python -I -B -S review.py ../prepared --receipt examples/correction.json --resolve examples/resume.json
```

**The worker claimed the attempt but never reached the simulator.** DISPATCHED marks the point after which the ledger alone cannot prove absence. A lookup returns UNKNOWN. Check the original attempt and ask the local provider to record a final refusal if no effect exists.

```sh
python -I -B -S review.py ../uncertain --receipt examples/correction.json --fault after-dispatch
python -I -B -S review.py ../uncertain --receipt examples/correction.json
python -I -B -S review.py ../uncertain --receipt examples/correction.json --resolve examples/fence.json
python -I -B -S review.py ../uncertain --close 2026-12-01T16:00:00Z
```

The provider atomically checks for an existing effect or bars that exact attempt, including a delayed arrival. A refusal remains an open duty for a steward. A subsequent receipt for a different request cannot close it. An ordinary read with no matching row cannot prove absence.

**The worker stopped after the effect.** Readback finds the one accepted effect without a second submit.

```sh
python -I -B -S review.py ../landed --receipt examples/correction.json --fault after-submit
python -I -B -S review.py ../landed --receipt examples/correction.json
```

A private resolution follows the [dispatch](../examples/resume.json) or [provider check](../examples/fence.json) example. Review the actual receipt, copy the exact `event` and current `resolution_basis` into `event` and `basis`, record the responsible reviewer and UTC time, then supply `--resolve`. The basis includes the payload, revision, event and current outcome. It does not authenticate the person. The ledger records claims in `trail`, reviewer input in `resolution` and observations in `readback`. A legacy STARTED row is uncertain. A conflict stays DISPUTED.

These are local rehearsals. Keep both databases together in a trusted folder. Never reset one side to retry. A real integration would need provider guarantees for idempotency, authoritative readback, retention and a final refusal. Without those guarantees keep unknown effects on hold.
