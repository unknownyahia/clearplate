# P-013: A nested heredoc ran stray lines in my shell

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Process |
| Found | 23 December 2026, while writing the README changes in this review |
| Guard | `docs/PRINCIPLES.md#working-rules` |

## Identify

A Python script passed to the shell through a heredoc ended at a line `EOF` inside the README text it was writing, so the shell ran the rest of the script as commands. All of them failed on missing arguments, and `git status` showed the working tree unchanged.

## Diagnose

The outer heredoc and the text inside it used the same delimiter. Root cause: a script that carries arbitrary text was passed inline instead of from a file.

## Design

Escape the inner text: rejected, because it is fragile. Write long scripts to files, and give heredocs a delimiter the content cannot contain: chosen.

## Push through

The change was made again from a script file. The rule is in the working rules.

## Never again

The working rules in `docs/PRINCIPLES.md` carry the rule. Lesson: text that is data must never be able to become a command.
