# P-024: The README's counts went stale

| Field | Value |
| --- | --- |
| Status | Closed, 25 December 2026 |
| Part | Documentation |
| Found | 25 December 2026, while checking the facts for a plain-language guide to the project |
| Guard | `tests/test_docs.py::test_readme_counts_match_the_repository`, `docs/implementation/check_guards.py` |

## Identify

The README's Highlights said "150 tests" and "21 problems and 21 decisions". The repository had 152 tests and 22 problems: the change of 24 December 2026 that closed P-022 added a test and a problem but left the Highlights as they were.

## Diagnose

- The Highlights were written on 23 December 2026 with that day's counts. Each count moves with ordinary work: a new test adds one, and every new problem or decision adds one more, because `tests/test_process.py` checks each record as a test of its own.
- Nothing compared the README's numbers with the repository. The change workflow (branch, pull request, CI, changelog) has no step that rereads the Highlights.
- The acceptance count, 914 checks, moves only when the checker changes, and counting it means running the acceptance steps, which take minutes. On 25 December 2026 the six steps passed 914 checks, so that number was still right.

Root cause: counts that change with every change were typed by hand, and no test counted them again.

## Design

- Take the numbers out of the Highlights: rejected. They show the size of the work at a glance, which is what the Highlights are for.
- Write "more than 150 tests": rejected. It stays true by saying less, and the problems and decisions would still drift.
- A test that counts the tests, problems and decisions again and compares them with the Highlights: chosen. It collects the whole suite as CI runs it, acceptance included, and counts the files in the two logs. The acceptance count stays out of it, because counting it needs the acceptance run; it is rechecked by hand when the checker changes.

## Push through

The Highlights now say 156 tests, 24 problems and 21 decisions, as counted after this change. Their line on the capture now names the capture behind the public release of 22 December 2026 (83,103 inspections), so it no longer reads like the first live capture that day, which the README describes further down and which found 83,080.

## Never again

A test reads the Highlights line, collects the whole suite as CI runs it, counts the problem and decision files, and fails unless all three numbers match. `check_guards.py` changes the README's test count and expects the test to fail. Lesson: a number that changes with the work is counted by code, not remembered by a person.
