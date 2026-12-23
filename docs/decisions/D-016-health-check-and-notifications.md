# D-016: Surface problems with a health check and Mac notifications

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Operations |
| Revisit when | A notification is missed in practice, or the job moves to an always-on host |
| Related | [P-009](../problems/P-009-scheduled-failures-were-silent.md), [contracts §19](../implementation/CONTRACTS.md#19-health) |

## Context

Failures of the scheduled job were recorded but never surfaced (P-009).

## Decision

`wake-inspections health` computes measures and problems from the receipts alone, with no lock and no writes. The cycle runs it after every run, logs it, and on a Mac shows a notification while a problem lasts.

## Alternatives

### Email alerts

Why not: They need mail credentials and a sending service kept on the Mac.

### A banner on the dashboard

Why not: The dashboard reads only the public bundle (D-010) and is not open most days.

### An external heartbeat service

Why not: Another account and dependency. It is worth adding with an always-on host.

## Consequences

A persistent problem notifies twice a day until it is fixed. The checks are objective: each has a threshold in contracts §19. A schedule that stops altogether cannot notify: the cycle records its own runs, so the health check reports `CYCLE_SILENT` when it is run by hand or when the schedule resumes ([P-015](../problems/P-015-a-stopped-schedule-left-no-trace.md)), but nothing alerts while the stop lasts. That remaining risk is the reason to add the external heartbeat with an always-on host.

## History

- 2026-12-23: built and tested.
- 2026-12-23: the cycle records each of its runs and the check reports a schedule that stopped (P-015).
