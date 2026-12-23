# P-008: The Step 5 check-in date was computed by hand

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Process and study schedule |
| Found | 22 December 2026, when listing what was left |
| Guard | `tests/test_health.py::test_weekly_captures_follow_the_real_schedule` |

## Identify

I set the Step 5 check-in for 12 January 2027, 21 days after the first capture. At that date the promotion rule in section 7 is not yet met.

## Diagnose

The cycle captures 6.5 days after the newest capture, at the next 10:17 or 22:47 slot, so the captures fall on 22 and 29 December and 4 and 11 January and span about 20 days. The rule needs at least 21 days, which the capture of 18 January first meets. Root cause: a date that follows from the schedule's rules was worked out by hand instead of by those rules.

## Design

Move the reminder: rejected on its own, because it fixes this date only. Compute readiness from the receipts every time: chosen. `wake-inspections health` reports the run of weekly captures and notes `STEP5_READY` when the rule is met.

## Push through

The health check measures weekly captures. The 12 January check-in stays for preparation, and the decision waits for `STEP5_READY`.

## Never again

A test replays the real capture times and checks that the rule is met on 18 January and not before. Lesson: derive dates that depend on a schedule from the schedule's own code.
