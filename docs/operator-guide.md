# Recover a lost reply without repeating a write

Start with a private empty directory outside this checkout. Use the same directory on every line. Replace `LOCAL-TRIAL` with its path. The provider, delivery journal and clock are local examples.

```sh
python -I -B -S review.py LOCAL-TRIAL --receipt examples/correction.json --fault lost
python -I -B -S review.py LOCAL-TRIAL --receipt examples/correction.json
python -I -B -S review.py LOCAL-TRIAL --receipt examples/restored.json
python -I -B -S review.py LOCAL-TRIAL --close 2026-12-01T15:01:00Z
```

The first call exits 3. The provider has one effect and the caller has no answer. The second call reads back the **same event**. Look for `CONFIRMED` with `submitted` false. The [restoration](../examples/restored.json) is a new, linked compensating action. It leaves the original correction visible. At close inspect the outstanding duty against its original deadline.

## Minimum provider contract

| Boundary | Requirement | Stop when |
|---|---|---|
| Admit | Independently authorize the exact actor, scope, snapshot and decision. Bind one event key to one canonical body. | Same key, different body or stale evidence |
| Submit | Persist intent before the call. The provider must durably deduplicate the key and body across restarts. | No durable key or uncertain outcome |
| Read back | Retrieve the same event and verify the entire effect, including revision, record and both branches. | Read unavailable, partial or contradictory |
| Recover | Keep the original duty reserved during uncertainty. Poll the same event after a lost reply. | Explicit refusal or disagreement needs the steward |
| Compensate | Require fresh authority, link the inverse effect to the original and check current state. Preserve both receipts. | A later edit intervened or the proposed inverse differs |

For another rehearsal use a new directory and a CRM Reconcile `decision-readback/1` or its inner `operator-receipt/1`. Compare the [correction](../examples/correction.json) with the restoration before changing anything. A retry must keep the original event and payload. Minting a replacement key hides a duplicate.

Run `--fault refuse`, `unavailable`, `partial` or `conflict` on separate fresh attempts. `UNKNOWN` keeps capacity reserved. Ask for a readback. A refusal stops that attempt. A dispute requires an independent reconciliation. Never convert silence into a definitive refusal. A local readback alone gives no production authority.

The simulator makes failures reproducible. A real integration must supply authenticated access, atomic persistence, provider retention and key scope, bounded polling, reconciliation ownership, audit retention and a separately approved compensation path. Without those guarantees keep delivery disabled.
