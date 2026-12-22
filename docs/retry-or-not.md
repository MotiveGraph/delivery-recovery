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
