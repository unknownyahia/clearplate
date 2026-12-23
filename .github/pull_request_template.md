## What and why

<!-- One or two sentences on what changes and why. -->

## Problem

<!-- The problem this fixes, if any, as docs/problems/P-xxx. Write the file before the fix. -->

## Decision

<!-- The decision record for a lasting choice, if any, as docs/decisions/D-xxx, with its alternatives. -->

## Guard

<!-- The test, check or written rule that stops the same mistake from happening twice. -->

## Measured

<!-- What was measured and the result, measured the same way before and after where it applies. -->

## Before merging

- [ ] `CHANGELOG.md` says what changed and why
- [ ] The README's Status section is current, if something opened or closed
- [ ] CI passes: lint, formatting and the full suite with acceptance
- [ ] If a guard or the code it guards changed, `uv run python docs/implementation/check_guards.py` catches every recorded mistake
