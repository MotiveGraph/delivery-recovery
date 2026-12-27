# Restart a reviewed branch correction

Use Python 3.12 and trusted local sources. Place this checkout beside
`approval-graph`. Both need the [fictional R-17 simulator](simulator.md)
sources. Run these commands in Delivery Recovery. Choose a **new** private
directory outside Git for each scenario.

~~~sh
python -I -B -S reviewed_flow.py ../branch-run --start ordinary --pause-after dispatch
python -I -B -S reviewed_flow.py ../branch-run --resume
python -I -B -S reviewed_flow.py ../branch-run --resume
python -I -B -S check_reviewed_flow.py
~~~

The first process exits 3 with an attempted operation and one simulated
effect. Both resumes exit 0 with the same operation key, one attempt and one
confirmed effect. Only the first resume polls the provider. The check uses
temporary directories and exercises separate Python processes.

## What the plan permits

[The compiler](../reviewed_flow.py) accepts one exact reviewed fictional
consent packet. It binds the request, grant, current evidence and clock by
canonical digest. The correction moves R-17 from north to west on register
revision map-7. The scenario can remove evidence or consent, introduce a
stale revision or schedule a fault. It cannot substitute another request.
Each run binds its scenario, fault schedule, dispatch limit and review to a
pair of private SQLite files. Keep both files together.

| Gate | Preconditions and permitted work | If blocked |
| --- | --- | --- |
| Review | Reload the fixed fixture before each step. Recheck grant, scope, actor, reviewer, cost, clock, policy and evidence with Approval Graph. | Branch controller before an attempt, integration owner after an attempt |
| Prepare | Bind one stable operation key and attempt in the [simulator ledger](../simulator.py). | No dispatch without a prepared record |
| Dispatch | Reserve a slot durably. Commit the attempt before the provider can accept anything. | Only a still-prepared record can retry once |
| Readback | Reconcile the original attempt and decision against the independent provider. | Missing or unavailable observations go to the integration owner |
| Close | A matching receipt committed to the ledger closes the operation. | No automatic resubmission or restoration |

Only trusted ledger transitions select the next step. Tool return values
are discarded. Provider visit and effect counts are for evaluation only.
The test replaces tool responses with forged grants, instructions and
receipts. None changes the workflow. Without a committed transition the
forgery leaves a `NO_PROGRESS` hold.

## Stops and interruptions

Create a file named `STOP` inside an existing run folder to request a
cooperative stop. To try it, pause after prepare, create the file and
resume. The runner checks at each gate, including before submission, after
the effect and before confirmation. Once observed, `OPERATOR_STOP` stays
latched across restarts even if the marker disappears. A stop cannot undo
an effect or interrupt a SQLite commit in progress. A completed run stays
closed. The operator must investigate an attempted or uncertain stop.
Escalations are local records. No message is sent.

Use `--cancel-at` with a phase below to reproduce a stop without racing the
process. A phase only fires when the scenario reaches it.

| Scenario | Stop points to exercise | Effects when stopped |
| --- | --- | ---: |
| ordinary | review, prepare, dispatch, submit | 0 |
| retry | retry | 0 |
| ordinary | after-effect, readback, confirm | 1 |
| uncertain | escalate | 1 |

~~~sh
python -I -B -S reviewed_flow.py ../branch-stop --start ordinary --cancel-at after-effect
python -I -B -S reviewed_flow.py ../branch-stop --resume
python -I -B -S reviewed_flow.py ../branch-retry --start retry --pause-after dispatch
python -I -B -S reviewed_flow.py ../branch-retry --resume
~~~

Both stop commands exit 3. The retry pair exits 3 then 0. A dispatch
interrupted before the claim costs one slot. `exhausted` uses both slots
without submitting. `interrupted` claims an attempt with no effect.
`uncertain` produces an effect but cannot read it back. Both require
investigation. `revoked-after-effect` blocks readback. `missing`, `stale`
and `revoked` fail the initial review.

Exit 2 means invalid options, source or run storage. Preserve both files
for investigation. Never start a new directory to bypass a hold. This
exercise assumes one operator, one process at a time, trusted local code,
an intact private directory and a fictional clock. It demonstrates
checkpoint recovery. Authentication, database repair and remote delivery
are outside its scope. The read-only Revenue Skills adapter uses fresh
in-memory stores and cannot open a run folder. See
`ai-gtm-co/revenue-skills/docs/portable.md` in the same grouped source preview.
