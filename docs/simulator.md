# Did the correction land?

Source preview for Python 3.12. Rehearse one fictional R-17 correction with trusted local copies of Delivery Recovery and Approval Graph beside each other. Both commands run from Delivery Recovery. The demo uses fresh temporary stores. No account, provider connection or credential is involved.

~~~sh
python -I -B -S simulator.py --approval-dir ../approval-graph --brief
python -I -B -S check_simulator.py --approval-dir ../approval-graph
~~~

| Stop point | Interrupted ledger | Recovery on the same key | Submits | Effects |
| --- | --- | --- | ---: | ---: |
| Before dispatch | prepared | Recheck consent, dispatch and confirm | 1 | 1 |
| After claiming the attempt, before effect | attempted | Uncertain, integration owner investigates | 0 | 0 |
| After effect | attempted | Confirm by readback | 1 | 1 |
| Before saving the receipt | attempted | Read again and confirm | 1 | 1 |

Omit `--brief` for `recovery-demo/1` JSON. Each row shows the interrupted and recovered ledger, the ordered trail, the responsible owner for any hold and an independent provider audit. Audit counts reveal the fixture truth for evaluation only. A worker must never use those counts to declare success or infer safe absence.

## Simulator contract

Supply the current [fictional consent packet](https://github.com/MotiveGraph/approval-graph/blob/main/examples/consent.json) on **every** step. The trusted policy module checks actor, owner, scope, exact arguments, evidence, reviewer, clock, cost, policy and revocation. Use a new private directory outside Git per case and keep both SQLite files together. Never replace a missing store with a fresh run to clear an uncertain outcome.

~~~sh
python -I -B -S simulator.py --approval-dir ../approval-graph --packet ../approval-graph/examples/consent.json --folder ../r17-run --tool prepare
python -I -B -S simulator.py --approval-dir ../approval-graph --packet ../approval-graph/examples/consent.json --folder ../r17-run --tool dispatch --fault after-effect
python -I -B -S simulator.py --approval-dir ../approval-graph --packet ../approval-graph/examples/consent.json --folder ../r17-run --tool readback
~~~

These independent processes return 0, 3 and 0. Inspect `simulation-step/1` JSON for state, reason and next owner. Accepted steps include an operation key, attempt ID, policy digests and any original key being reversed. Only confirmed readback supplies a receipt. An open attempt, interruption, uncertainty or hold exits 3. Invalid command inputs exit 2. The demonstration itself exits 0 when it completes, including its intentional hold.

| Tool | Durable rule | Optional fault |
| --- | --- | --- |
| `prepare` | Commit proposed intent, then prepared state. Bind the exact request and approval. | none |
| `dispatch` | Only a prepared record can claim the attempt. Commit attempted before calling the provider. | `before-dispatch`, `before-effect`, `after-effect`, `before-receipt` |
| `readback` | Poll an attempted or uncertain operation. Confirm only matching attempt, decision digest and valid receipt. | `unavailable`, `partial`, `conflict` |

The `rehearsal.sqlite` intent, trail, withdrawn grants and observations are separate from the `provider.sqlite` effects and visits. The key derives from scope, stable task and action. The provider deduplicates each key and attempt. The journal rejects changed payloads and stale clocks. It remembers a withdrawn or expired prepared grant. A replacement snapshot cannot silently extend it.

After `before-dispatch`, repeat dispatch with current consent. Every other interruption requires readback. The last fault leaves a provider observation without committing confirmation. An incomplete, disputed or missing observation keeps the integration owner responsible. Stop automatic work. A human may request a new readback after investigating. Repeating dispatch cannot repair an attempted operation. A closed action returns a safe no-op.

## Compensation

After the successful three commands, repeat the same sequence in the **same** directory using `../approval-graph/examples/compensation.json` for each packet and omit the fault. The separate restoration must match the original scope, task, owner and deal, invert the branches, cite new evidence and pass its own review. The original receipt is checked again. Only verified restoration marks the original compensated. Each independently approved operation has one simulated effect. The original history remains visible.

This single-case exercise assumes trusted source directories, intact local files and current snapshots supplied by the operator. It models interruption boundaries and SQLite transactions. It cannot establish remote provider behavior, authenticate reviewers or recover a lost database. It has no live adapter. The earlier delivery journal and its release format are unchanged.
