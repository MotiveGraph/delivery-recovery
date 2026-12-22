# Replay the decision

[Overview](../README.md) · [Operator guide](operator-guide.md) · [Original outputs](results.json)

Run each command from the root. Exit codes belong to the underlying program. The separate rehearsal command compares each output with the original example.

Keep all four steps in order. Replace `LOCAL-TRIAL` with the same new private directory outside the checkout. The single-command rehearsal uses an isolated temporary directory instead.

## Timeout after effect

~~~sh
python -I -B -S review.py LOCAL-TRIAL --receipt examples/correction.json --fault lost
~~~

Expected process exit `3`.

The simulator applied the correction. The caller lacks a reply. Keep the event open and preserve the original request.

## Same event readback

~~~sh
python -I -B -S review.py LOCAL-TRIAL --receipt examples/correction.json
~~~

Expected process exit `0`.

Event decision-22 now has a receipt. The simulator still reports one effect for that event.

## Restore original branch

~~~sh
python -I -B -S review.py LOCAL-TRIAL --receipt examples/restored.json
~~~

Expected process exit `0`.

Event decision-23 explicitly reverses decision-22. Its separate receipt preserves both decisions.

## Review outstanding duties

~~~sh
python -I -B -S review.py LOCAL-TRIAL --close 2026-12-01T15:01:00Z
~~~

Expected process exit `0`.

The simulated journal has one compensation and no open duty at 15:01. Check the next source export separately.

## Before accepting a different result

1. Save the original input and the rule or cutoff in force. Record who supplied each.
2. Change one fact in a separate copy. Write down the result you expect before running it.
3. Compare the complete evidence with a person who owns that decision. Stop on an unexplained difference.

### A useful challenge

Repeat the correction command in the same folder after confirmation. Inspect submitted and the effect count for that original event. Then use the distinct restoration and close commands. Two confirmed events include one compensating action.

### Boundary

The provider here is a local simulation. A live integration needs an actual lookup contract, durable event uniqueness and an owner for uncertain outcomes. The demo cannot guarantee delivery semantics at a third party.
