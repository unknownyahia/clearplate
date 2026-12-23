# D-009: Run the scheduled job on the Mac for now

| Field | Value |
| --- | --- |
| Status | Accepted, temporary |
| Decided | 22 December 2026 |
| Part | Operations |
| Revisit when | The health check reports `ORIGIN_MISSED`, or `CAPTURE_OVERDUE` twice in a quarter, and before the release decision |
| Related | [P-009](../problems/P-009-scheduled-failures-were-silent.md), [D-016](D-016-health-check-and-notifications.md) |

## Context

The plan (§10) calls for a reproducible Docker image and a private scheduled worker on a host that is always on. The study needs a capture every week and a sealing on the last day of every month.

## Decision

launchd on the user's Mac runs `wake-inspections cycle` at 10:17 and 22:47 from a separate runtime (D-011). A run missed while the Mac sleeps happens when it wakes.

## Alternatives

### An always-on cloud host with Docker

Why not: Setup time and a monthly cost, for one maintainer, weeks before the first sealing. It remains the target if the Mac proves unreliable.

### A scheduled CI workflow

Why not: The workspace holds private data and grows by about 190 MB a week, and it must persist between runs, which CI runners are not meant for.

## Consequences

A month's forecasts are lost if the Mac is off or asleep for the whole scoring window. The health check now reports such a miss.

## History

- 2026-12-22: launchd job installed.
- 2026-12-23: health check and notifications added (D-016).
