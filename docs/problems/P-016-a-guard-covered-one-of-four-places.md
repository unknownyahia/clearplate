# P-016: A guard covered one of the four places it was meant to guard

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Process |
| Found | 23 December 2026, by reintroducing each recorded mistake in a scratch copy and running its guard |
| Guard | `docs/implementation/check_guards.py`, `tests/test_public.py::test_rollback_to_an_earlier_bundle`, `tests/test_research.py::test_development_path_end_to_end` |
| Decision | [D-017](../decisions/D-017-keep-approval-files-with-their-runs.md) |

## Identify

Four commands keep a copy of their approval file in their receipt ([D-017](../decisions/D-017-keep-approval-files-with-their-runs.md)), but only `publish` had a test for it. Seventeen recorded mistakes were put back one at a time and 14 were caught. The three missed were these: with the copy removed from `rollback`, `research approve-model` or `research register`, every test still passed.

## Diagnose

The test was written for the first command changed, and the other three were taken to be covered because they share the same helper. Nothing checked that a guard fails when its mistake comes back. Root cause: a guard was trusted because it existed, not because it had been seen to catch its mistake.

## Design

Review the guards by reading them: rejected, because reading is how the gap was missed. Add the missing tests, and keep a script that puts each recorded mistake back in a scratch copy and expects its guard to fail: chosen.

## Push through

The rollback test and the study's end-to-end test now check the approval file each run kept. `docs/implementation/check_guards.py` reintroduces 17 recorded mistakes; on 23 December 2026 all 17 were caught, against 14 of 17 before the new tests.

## Never again

`check_guards.py` runs whenever a guard or the code it guards changes ([principles](../PRINCIPLES.md#how-a-change-is-made)). Lesson: a guard counts only after it has been seen to fail on its mistake.
