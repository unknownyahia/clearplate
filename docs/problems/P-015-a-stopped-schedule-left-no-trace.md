# P-015: A stopped schedule would have left no trace

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Operations |
| Found | 23 December 2026, reading the receipts in the Mac's workspace while writing the changelog |
| Guard | `tests/test_health.py::test_a_stopped_schedule_is_a_problem`, `tests/test_health.py::test_the_cycle_logs_its_health_and_notifies_on_a_problem` |
| Decision | [D-016](../decisions/D-016-health-check-and-notifications.md) |

## Identify

The Mac's workspace held 280 run receipts and none from the scheduled cycle. When nothing is due, the cycle writes only to its log, which lives outside the workspace. So nothing in the workspace showed whether the schedule had run at all, and the health check could not tell a stopped schedule from an idle one.

## Diagnose

The fix for [P-009](P-009-scheduled-failures-were-silent.md) put the alarm inside the job it watches. The cycle reports a step that fails, but a schedule that stops altogether, because the job was unloaded, the runtime broke or the workspace moved, runs no health check and shows no notification. Root cause: the watched job was its own only witness.

## Design

- A monitoring service that each run pings and that alerts when the pings stop: rejected for now. It adds an outside service and an account for one job on one laptop; [D-016](../decisions/D-016-health-check-and-notifications.md) names when to revisit.
- A second launchd job that only runs the health check: rejected, because it shares the machine, launchd and the runtime, so it fails in the same ways.
- The cycle records every run in the workspace, and the health check reports `CYCLE_SILENT` when the newest run ended more than two days ago: chosen. A health check run by hand shows a stop, and so does the first cycle after one.

## Push through

The cycle appends one line per run to `private/cycle_runs.jsonl`, with its times, the steps it planned, its exit and the problems it found ([contracts §19](../implementation/CONTRACTS.md#19-health)). The health check reports the record as the `cycle` measure, the `CYCLE_SILENT` problem and, before the first run, the `NO_CYCLE_RUNS` note. The Mac's workspace starts its record at the first cycle after this change is installed. The question it raised was answered by the cycle's log on the Mac: on 22 December the schedule had run twice, at 12:37 and 19:47 UTC, both times with nothing due, and launchd reported two runs with a last exit code of 0. The record itself began with the scheduled run of 23 December 2026 at 07:17 UTC: one line in `private/cycle_runs.jsonl`, finished, exit 0, nothing due and no problems.

## Never again

Two tests: one reads a record whose newest run is older than two days, and one runs the cycle twice, a week apart, and finds both runs recorded and the gap reported. Lesson: a monitor must not depend only on the thing it monitors, and where it still does, the remaining risk is written down with its trigger.
