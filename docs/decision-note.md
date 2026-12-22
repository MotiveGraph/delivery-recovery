# Did the first operation land before the reply was lost?

**Read back the original operation.** The example begins with an unknown outcome. A matching receipt confirms one simulated effect. The recovery performs zero additional submissions and retains the original due time.

## Run the first decision

From the repository root, run these commands one at a time with the [documented runtime](../README.md). They create a new folder of fictional data next to the checkout. Use an empty destination. Leave the first folder unchanged for comparison.

```sh
python -I -B -S handoff.py --init ../delivery-recovery-input
python -I -B -S handoff.py --folder ../delivery-recovery-input
```

Expect **`REVIEW` (exit 0)**. Check the [first decision](example-decision.json) before interpreting a nonzero exit. The program cannot authorize an operational change.

## Change one thing

Create a second copy of the practice data.

```sh
python -I -B -S handoff.py --init ../delivery-recovery-second
```

Use `examples/restored.json` from the repository in place of the practice folder’s `correction.json`.

```sh
python -I -B -S handoff.py --folder ../delivery-recovery-second
```

Expect **`INVALID` (exit 2)**. A reversal cannot stand in for a new correction. Recover the correct event receipt and use the linked journal when the history matters. Compare the [second decision](changed-decision.json) with the first. An invalid or unverified input supplies no decision amounts.

## Take it to the owner

**Integration owner** · Match the original event, business scope, provider receipt and observed state. Escalate any conflict or unavailable lookup. A transport timeout alone cannot establish whether the business action happened.

Keep this note in the approved internal system. Use a reference to restricted evidence instead of copying rows into the note.

| Record | What the next person needs |
| --- | --- |
| Decision | The request, scope and action still blocked |
| Evidence | Source revision, cutoff with timezone and private reference |
| Accountability | Responsible owner, original deadline and next review time |
| Resolution | Decision, approving person, time and a way to check the result |

## Check the next cycle

Track unknown deliveries, time to resolution and duplicate effects per distinct operation. Keep unresolved lookups in the report until the actual state is known.

[Map your data](bring-your-data.md) · [Operating limits](operator-guide.md) · [Return to Delivery Recovery](../README.md)
