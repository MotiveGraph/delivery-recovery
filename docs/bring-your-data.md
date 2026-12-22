# Bring your own data

[Overview](../README.md) · [Operator guide](operator-guide.md) · [Workflow contract](../workflow.json) · [Decision schema](decision.schema.json)

**Integration owner** · Rehearse a lost reply and read the same simulated event back once.

[Map the files](#input-map) · [Read the decision](#what-to-take-to-the-meeting) · [Run the supplied case](#reproduce-the-supplied-decision)

## Set up a separate folder

Use Python 3.12 from the root of a complete copy. The commands use the standard library. No service or package installation is required.

Run both lines once unchanged to practice. The first creates a new sibling folder containing fictional inputs. The second reads that folder and returns the same decision in supplied mode. A copied example is still fictional.

~~~sh
python -I -B -S handoff.py --init ../delivery-recovery-input
python -I -B -S handoff.py --folder ../delivery-recovery-input
~~~

Work in an approved private location. Keep originals read-only. Collect one complete, authorized cut and replace the examples together. Use opaque IDs wherever the contract permits. Keep credentials and unrelated records out.

## Input map

| File relative to the new folder | Example in this project |
| --- | --- |
| `correction.json` | [examples/correction.json](../examples/correction.json) |

Supply an initial correction receipt. The program starts a fresh local simulation, loses the response and checks the same event. It cannot query a real provider. Preserve the authoritative event and use a supported lookup if a live response is missing.

**Change one thing in a practice copy.** Use examples/restored.json in place of correction.json in the practice copy. A restoration requires its earlier event. Use the durable example to test a linked reversal.

[See the changed decision](changed-decision.json) · Expected state `INVALID`.

## What to take to the meeting

**Integration owner** — Compare `lost_reply` with `readback`. Then inspect `submitted_again` and `simulated_effects`. A second request could produce an additional effect even if the payload is unchanged.

Confirm an authoritative lookup exists before relying on recovery from a lost response.

| What the command checks | What the owner still needs to establish |
| --- | --- |
| Receipt contract | Actual provider state |
| Same event after loss | Provider support for event lookup |
| Simulated effect and resubmission count | Live delivery or restoration |

Read the two columns independently. They list the scope of the review and the questions outside it.

## Save the decision privately

Append `--save` and a new path outside the project to an example or folder run. For a separate receipt from the practice folder, run the line below.

~~~sh
python -I -B -S handoff.py --folder ../delivery-recovery-input --save ../delivery-recovery-decision.json
~~~

The result contains a state, an owner, the scope of the check and the next action. Completed checks also include facts and a fingerprint of the input bytes, controls, workflow and edition. A match supports repeatability. It cannot authenticate the person or system that supplied the files.

| Exit | Meaning | Owner action |
| --- | --- |
| 0 | REVIEW or successful setup | Read the evidence before approving any change. |
| 3 | HOLD | Keep the restriction in force. Follow the next action. |
| 4 | UNVERIFIED | Reacquire missing, changed or out-of-scope evidence. |
| 2 | INVALID or command error | Check the parameters, formats and output path. Ignore any incomplete output. |

Reacquire the complete correction receipt for a new event. Use the full journal for linked reversals or prior state.

A completed replay and a decision answer different questions. The replay can pass while the decision is HOLD. Missing evidence can also cause a parser to reject a file. Treat every nonzero status as a stop.

## Reproduce the supplied decision

~~~sh
python -I -B -S handoff.py --describe
python -I -B -S handoff.py --example
~~~

**REVIEW** · Readback confirms one simulated effect after a lost response. No second submission occurs.

UNKNOWN describes the observed response. CONFIRMED describes a later lookup of the same event. The simulated effect count stays at one. A new run starts with a fresh journal.

[Inspect the fictional decision](example-decision.json). Verify your provider can look up the original event. This rehearsal cannot confirm a live delivery.

## Local operating limits

- Only the named files are read from the input folder. Extra files are ignored. Use regular local files, up to 8 MiB each and 32 MiB combined. Individual engines can impose tighter limits.
- Review runs use a temporary local copy and reread the named inputs before returning facts. Use an approved temporary directory. An interrupted run can leave temporary files.
- Keep amounts in the reported currency and unit. Never add overlapping exposure across reports. A missing value is unknown.
- Keep the receipt private. It can expose commercial values even without raw rows. Recheck source freshness, permissions and earlier decisions before taking action. No command here sends, writes back to a provider or grants approval.

[Privacy and reporting](../SECURITY.md) · [Type and illustration notices](design/README.md)
