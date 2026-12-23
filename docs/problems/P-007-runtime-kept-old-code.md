# P-007: Updating the scheduled job's runtime would have kept the old code

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Operations |
| Found | 22 December 2026, by testing the update command before the user ran it |
| Guard | `tests/test_docs.py::test_runtime_updates_rebuild_the_package` |
| Decision | [D-011](../decisions/D-011-separate-runtime-for-the-schedule.md) |

## Identify

The README said to rerun `uv sync --frozen --no-default-groups --no-editable` into `~/ClearPlate/runtime` after changing the code. In a scratch copy, that command reported nothing to do, and the installed module did not contain the change.

## Diagnose

uv reuses its build of a local package unless the package's version or project files change, and the version stayed 0.2.0. Root cause: the instruction was written from how uv was expected to behave, not from a test of how it behaves.

## Design

Raise the version on every change: rejected, because it is easy to forget. Point the schedule at an editable install of the working copy: rejected, because the job would then run code in the middle of being edited. Add `--reinstall-package wake-inspections`, which rebuilds the package every time: chosen.

## Push through

The README's runtime command carries the flag and says why. The user's runtime was rebuilt with it, and the install log showed the package replaced.

## Never again

A test checks that every runtime command in the README rebuilds the package. Lesson: test an instruction in a scratch environment before handing it over.
