# P-010: The architecture figure missed a command

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Documentation |
| Found | 22 December 2026, while checking the figure after the catalog review |
| Guard | `tests/test_docs.py::test_every_command_is_documented` |

## Identify

The command bar in the architecture figure listed every command except `research approve-model`, which also needs an approval file.

## Diagnose

The bar's text is typed by hand in `docs/architecture/source/views.py`, and nothing compared it with the commands the CLI defines. Root cause: two copies of the same list with no check between them.

## Design

Generate the bar from the CLI: rejected for now, because the figure source must stay a plain, reviewable drawing. Keep the list by hand and test it against the parser: chosen.

## Push through

The bar was fixed on 22 December. On 23 December a test began reading the commands from the parser, and it covers the README's command table too; the new `health` command was added to both before the test was turned on.

## Never again

The test fails when a command is missing from the README table or the figure. Lesson: when the same fact lives in two places, a test must compare them.
