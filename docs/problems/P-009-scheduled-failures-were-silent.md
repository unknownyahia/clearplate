# P-009: Failures of the scheduled job were silent

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Operations |
| Found | 23 December 2026, by the review against the project's principles |
| Guard | `tests/test_health.py::test_the_cycle_logs_its_health_and_notifies_on_a_problem`, `tests/test_health.py::test_missed_origins_and_overdue_labels_are_problems`, `tests/test_health.py::test_overdue_and_failing_captures_are_problems` |
| Decision | [D-016](../decisions/D-016-health-check-and-notifications.md) |

## Identify

A failed capture, a run that never finished or a scoring window that passed while the Mac slept left traces only in the receipts and in `~/Library/Logs/ClearPlate/cycle.log`. Nobody reads those every day, and a missed window loses that month's forecasts for good.

## Diagnose

The system recorded every problem but surfaced none. The plan asked for alerts after missed pulls and a maintainer who reviews them; the build had the records but not the alert. Root cause: identifying a problem was left to a person remembering to look.

## Design

See [D-016](../decisions/D-016-health-check-and-notifications.md): a read-only `health` command that computes objective measures and problems from the receipts, run by the cycle after every run, with a Mac notification on any problem.

## Push through

`src/wake_inspections/health.py`, the `health` command, section 19 of the contracts, and the cycle now ends with the check and its notification.

## Never again

Tests check each problem the health check raises and that a failing cycle logs a notification. Lesson: a problem that is recorded but not surfaced is still a problem.
