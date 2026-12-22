<h1><picture>
  <source media="(max-width: 600px)" srcset="docs/cover-small.svg">
  <img src="docs/cover.svg" width="1200" alt="Delivery Recovery · A lost reply leaves one effect. Reading it back confirms the change without a second submission. Fictional example.">
</picture></h1>

[**Run the example**](#run-the-example) &nbsp; · &nbsp; [Retry or Not?](docs/retry-or-not.md) &nbsp; · &nbsp; [Compare two decisions](docs/decision-note.md) &nbsp; · &nbsp; [Use your data](docs/bring-your-data.md) &nbsp; · &nbsp; [Operator guide](docs/operator-guide.md) &nbsp; · &nbsp; [Input](examples/correction.json) &nbsp; · &nbsp; [Saved results](docs/results.json) &nbsp; · &nbsp; [Source](motivegraph_ledger/delivery.py)

**A lost reply leaves one effect. Reading it back confirms the change without a second submission.**

An operator submits a correction. The simulated provider records it, then its reply disappears. The journal has an unresolved obligation. A fresh event ID could apply the correction twice.

## Run the example

Open a terminal at the root of the extracted folder. Use Python 3.12. The fictional example runs locally without installing packages or connecting an account.

~~~sh
python -I -B -S try_case.py
python -I -B -S try_case.py --json
~~~

The first command checks each saved outcome. The second prints the evidence behind it. Exit 0 from the rehearsal means the outputs match, including any holds. Open [Review.html](Review.html) locally to make your own call and compare the outcomes.

## Can the operator safely retry after a timeout?

<picture>
  <source media="(max-width: 600px)" srcset="docs/decision-small.svg">
  <img src="docs/decision.svg" width="1080" alt="A lost reply leaves one effect. Reading it back confirms the change without a second submission. Fictional case.">
</picture>

| Scenario | Result | Interpretation |
| --- | --- | --- |
| Lost reply | **1 effect** | The simulator applied the correction. The caller lacks a reply. Keep the event open and preserve the original request. |
| Read back | **0 new submits** | Event decision-22 now has a receipt. The simulator still reports one effect for that event. |
| Restore | **1 reversal** | Event decision-23 explicitly reverses decision-22. Its separate receipt preserves both decisions. |
| Close | **0 open** | The simulated journal has one compensation and no open duty at 15:01. Check the next source export separately. |

Compare the correction with the [linked restoration](examples/restored.json). Trace the original event, the event it reverses and the two separate receipts in [the local results](docs/results.json).

## How the decision works

Persist the intended event before calling the simulator. Keep the same event and body while the outcome is uncertain. A readback can confirm the original submission. A later reversal needs a new event linked to the first one.

## Change the inputs

Copy the necessary inputs to a private folder outside the repository. Preserve a baseline and use a separate, authorized source for the facts that govern the decision. Start with the bundled example below.

Replace `LOCAL-TRIAL` with the path to a new private directory outside the checkout. Keep the path unchanged for the four commands. The first call intentionally exits 3.

~~~sh
python -I -B -S review.py LOCAL-TRIAL --receipt examples/correction.json --fault lost
python -I -B -S review.py LOCAL-TRIAL --receipt examples/correction.json
python -I -B -S review.py LOCAL-TRIAL --receipt examples/restored.json
python -I -B -S review.py LOCAL-TRIAL --close 2026-12-01T15:01:00Z
~~~

Repeat the correction command in the same folder after confirmation. Inspect submitted and the effect count for that original event. Then use the distinct restoration and close commands. Two confirmed events include one compensating action.

[Follow the input rules](docs/operator-guide.md) · [See the exact commands and exit codes](docs/replay.md)

## Who decides next

Reserve capacity until the original outcome is known. Confirm the receipt against the next authoritative export. If a restoration is authorized, retain both records and compare their links before marking the duty closed.

The provider here is a local simulation. A live integration needs an actual lookup contract, durable event uniqueness and an owner for uncertain outcomes. The demo cannot guarantee delivery semantics at a third party.

## Review a folder

Readback confirms one simulated effect after a lost response. No second submission occurs. This is the fictional input for the folder command.

~~~sh
python -I -B -S handoff.py --example
~~~

Expect `REVIEW` and exit 0. Verify your provider can look up the original event. This rehearsal cannot confirm a live delivery.

[Set up your own folder](docs/bring-your-data.md) · [Expected summary](docs/example-decision.json) · [Change one condition](docs/changed-decision.json) · [Command reference](workflow.json)

## In the next review

Track unknown deliveries, time to resolution and duplicate effects per distinct operation. Keep unresolved lookups in the report until the actual state is known.

[Compare both results and prepare the owner’s decision note](docs/decision-note.md)

## Scope and feedback

Version 0.3.0. See the [rights notice](LICENSE). This edition adds no project-wide open-source license. After extraction, open [Handbook.html](Handbook.html) to search the guides offline. On GitHub the HTML links display source code. [Safe use](SECURITY.md) · [Report a discrepancy](CONTRIBUTING.md)

[Type and illustration notices](docs/design/README.md)
