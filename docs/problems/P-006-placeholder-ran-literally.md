# P-006: A placeholder in a command block ran as written

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Process |
| Found | 22 December 2026, in the user's next commit |
| Guard | `tests/test_docs.py::test_command_blocks_run_as_written` |

## Identify

I gave the user a block of git commands to paste, with `<your GitHub email>` in it. The user ran it as written, and the next commit carried that text as its author email.

## Diagnose

A runnable block mixed commands with text meant to be replaced. People paste such blocks whole, and nothing in the block stops it from running. Root cause: instructions that depend on the reader editing them.

## Design

Warn in the text to replace the value: rejected, because the warning is easy to miss and the block still runs. Write every block so that it runs as written and computes its own values (the git user name, the newest candidate, the bundle that is live): chosen.

## Push through

The email was corrected, and the history was rewritten with the right author before anything was shared. The README's replay, approval and analysis-check blocks now fill in their own values.

## Never again

A test scans every shell block in the README and the docs for placeholders. Lesson: a block the user will paste must run as it stands.
