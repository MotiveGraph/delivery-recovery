<h1><picture>
  <source media="(max-width: 600px)" srcset="docs/cover-small.svg">
  <img src="docs/cover.svg" width="1200" alt="Delivery Recovery · Check whether an update landed before submitting it again.">
</picture></h1>

**A timeout can follow a successful CRM write.** Rehearse the recovery path with a correction receipt and a local provider simulator. A new event ID on retry can apply the same business change twice.

```sh
python -I -B -S handoff.py --example --brief
```

**REVIEW (0).** The reply disappears after one simulated write. Readback finds the original effect without resubmitting it. Run locally with Python 3.12.

**Try with a coding agent**

> Rehearse the lost reply locally. Show the observation that distinguishes a completed write from an unknown outcome. Explain when a retry must stop. Do not connect to a provider.

[Agent starter](docs/starter.md) · [Run an agent review](docs/agent-run.md) · [Compare runs](docs/agent-run.md#compare-two-reviews)

[**Use your data**](#use-your-own-data) &nbsp; · &nbsp; [Output JSON](docs/example-decision.json) &nbsp; · &nbsp; [Retry or Not?](docs/retry-or-not.md) &nbsp; · &nbsp; [Delivery journal](motivegraph_ledger/delivery.py)

| Recovery after an uncertain write | What to expect |
| --- | --- |
| **Bring** | One correction receipt with its original event identity, target, revision and deadline. |
| **Read** | The initial unknown outcome, a lookup of the same event and the number of simulated effects. |
| **Integration owner** | Confirm that your actual provider supports a matching lookup. Keep conflicting or missing evidence with the integration owner. |

Run `python -I -B -S handoff.py --example --brief` for a short decision with the example files. Add `--brief` to your `--folder` command for the same view of a private export. The saved JSON keeps the exact values for reconciliation.

## Can the operator safely retry after a timeout?

In this local simulation, the destination records a correction and loses the response. A readback confirms one effect with no second submission.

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

[Saved outcomes](docs/results.json) &nbsp; · &nbsp; [Correction receipt](examples/correction.json)

## Is a retry safe after a timeout?

Fictional replay with one change to the input.

| Receipt supplied | Original event | Unlinked reversal |
| --- | --- | --- |
| Confirmed simulated effects | 1 effect | Unknown |
| Resubmission | None | Blocked |
| Review | [REVIEW](docs/example-decision.json) | [INVALID](docs/changed-decision.json) |

Read back the original event before retrying. A reversal without its predecessor cannot establish what happened. Ask for the event pair.

[Reproduce the change](docs/bring-your-data.md) · [Copy an agent prompt](docs/starter.md) · [See the correction route](https://github.com/ai-gtm-co/revenue-skills/blob/main/docs/routes.md#correction)

## Resolve an uncertain delivery

**Bring these records.** A correction record with the original event identity, deadline and receipt evidence. [Field map](docs/bring-your-data.md#input-map) · [Next review](https://github.com/ai-gtm-co/reply-desk)

From this checkout, use Python 3.12. Create `../packets` once in a private folder outside Git. The first command creates a fictional packet. [Preflight](docs/agent-run.md#check-the-packet-before-review) checks the inputs. The last command checks that the same files reached the decision.

~~~sh
python -I -B -S agent.py init ../packets/delivery-recovery
python -I -B -S agent.py preflight ../packets/delivery-recovery --save ../delivery-recovery-ready.json
python -I -B -S agent.py run ../packets/delivery-recovery --expect ../delivery-recovery-ready.json --save ../delivery-recovery-decision.json
~~~

**Expected result · `REVIEW`.** The simulated readback confirms the original effect. Verify that the live system offers equivalent evidence before deciding on a retry. A business hold exits with code 3.

For a real review, build a separate packet from one authorized export set. Replace every sample file together and use fresh output names. The required paths inside `delivery-recovery/` are `correction.json`.

<details>
<summary>Open this review in Revenue desk</summary>

Use the matching [Revenue Skills installation](https://github.com/ai-gtm-co/revenue-skills/blob/main/docs/team.md) alongside this checkout. Start here, then switch into the sibling directory.

~~~sh
cd ../revenue-skills
python -I -B -S gtm.py workspace ../packets --out ../delivery-recovery-cut
python -I -B -S gtm.py run-all ../delivery-recovery-cut --exports ../packets --only delivery-recovery --out ../delivery-recovery-checks
python -I -B -S gtm.py dashboard ../delivery-recovery-cut --run ../delivery-recovery-checks --out ../delivery-recovery-desk.html
~~~

Open the local HTML file and select **Reviews** for the finding, next step and reviewer. Keep `delivery-recovery-checks/run.json` with the source cut. The [complete outbound review](https://github.com/ai-gtm-co/revenue-skills/blob/main/docs/team.md#outbound) requires the other packets too.

</details>

## Use your own data

Use Python 3.12 in the project root. Start in a private workspace with a new sibling folder. The first command creates sample files. The second reads that folder locally.

~~~sh
python -I -B -S handoff.py --init ../delivery-recovery-input
python -I -B -S handoff.py --folder ../delivery-recovery-input
~~~

Keep the original export read-only. Follow the [input map](docs/bring-your-data.md#input-map) to replace the sample files together for one authorized review. Run only the `--folder` command again. Keep the inputs and results outside Git.

**Read the result.** Compare `lost_reply` with `readback`. Then inspect `submitted_again` and `simulated_effects`. A second request could produce an additional effect even if the payload is unchanged.

[Operator guide](docs/operator-guide.md) · [Decision schema](docs/decision.schema.json) · [Save the decision privately](docs/bring-your-data.md#save-the-decision-privately)

## Review a folder

The folder command uses fictional inputs for this run. Readback confirms one simulated effect after a lost response. No second submission occurs.

~~~sh
python -I -B -S handoff.py --example
~~~

Expect `REVIEW` and exit 0. Verify your provider can look up the original event. This rehearsal cannot confirm a live delivery.

[Set up your own folder](docs/bring-your-data.md) · [Expected summary](docs/example-decision.json) · [Change one condition](docs/changed-decision.json) · [Command reference](workflow.json)

## Run the example

From the project root, use Python 3.12 to run the fictional case locally.

~~~sh
python -I -B -S try_case.py
python -I -B -S try_case.py --json
~~~

Use `--json` to inspect the evidence. A successful replay can include a held decision. Open [Review.html](Review.html) locally to compare the outcomes.

## How the decision works

Persist the intended event before calling the simulator. Keep the same event and body while the outcome is uncertain. A readback can confirm the original submission. A later reversal needs a new event linked to the first one.

## Change the inputs

Try one change in a separate practice copy. Keep the original as a baseline.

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

## In the next review

Track unknown deliveries, time to resolution and duplicate effects per distinct operation. Keep unresolved lookups in the report until the actual state is known.

[Compare both results and prepare the owner’s decision note](docs/decision-note.md)

Once the change is confirmed, rebuild the affected approval list in [Approval Graph](https://github.com/MotiveGraph/approval-graph) from a verified readback and the current register.

## Scope and feedback

Version 0.4.0. [MIT license](LICENSE) · [Scope and exclusions](NOTICE.md). After extraction, open [Handbook.html](Handbook.html) to search the guides offline. On GitHub the HTML links display source code. [Safe use](SECURITY.md) · [Report a discrepancy](CONTRIBUTING.md)

[Type and illustration notices](docs/design/README.md)

## The process stopped before the acknowledgment

Run `python -I -B -S receiver.py` to [compare three retry policies](docs/receiver.md) and see what the desk knows when an independent receiver loses a reply.

The [source preview and simulator contract](docs/simulator.md) show four interruptions and their recoveries side by side. Check current consent on each step and keep a missing result with the integration owner.

Try the [three interruption points](docs/retry-or-not.md#recover-a-stopped-worker) with separate local folders. A prepared attempt needs a reviewed dispatch. A dispatched attempt might have landed. Poll its original key. A missing result keeps the duty open until a definitive receipt or a provider-side refusal prevents a delayed request from landing. The SQLite simulator is the only provider.
