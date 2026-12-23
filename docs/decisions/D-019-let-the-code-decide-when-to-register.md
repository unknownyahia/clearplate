# D-019: Start the study on 1 March 2027 and let the code decide when it can be registered

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Study |
| Revisit when | The cycle's schedule or the Gate B capture floor changes, or missed captures leave fewer than eight weekly ones before the 28 February window |
| Related | [P-017](../problems/P-017-the-first-origin-missed-a-gate-b-rule.md), [D-008](D-008-prospective-registered-study.md), [contracts §3](../implementation/CONTRACTS.md#3-commands) |

## Context

Before the study is frozen, Gate B asks for eight consecutive weekly captures, Step 5 needs four over 21 days and visit history built with the promoted key, registration needs both models approved, and the first origin's scoring window must not have opened. With a first origin of 1 February 2027, only six weekly captures would exist ([P-017](../problems/P-017-the-first-origin-missed-a-gate-b-rule.md)).

## Decision

The first origin is 1 March 2027. `research register` refuses unless the first origin is the next one and its window has not opened, a workspace with live captures has at least eight consecutive weekly ones, the visit history exists, and both models are named and approved for shadow scoring. A fixture or replay workspace, which has no live captures, can still register to rehearse the study.

## Alternatives

### Keep 1 February with six captures

Why not: It lowers a floor set by the review to fit a date that was chosen without it.

### 1 April 2027 or later

Why not: 1 March already meets every floor, with ten weekly captures by its window; a later start only delays the evidence.

### Compute the earliest possible first origin from a projected schedule

Why not: It would copy the cycle's timing into a second place that could drift. Refusing at registration with the counts as they stand is simpler and cannot disagree with what happened.

## Consequences

The study's dates move by one month. The 1 March scoring window runs from 28 February at 08:00 to 1 March at 07:45, Qatar time. The first evidence cutoff is 25 September 2027, the first six origins (March to August 2027) are all labelled after 25 February 2028, and the study closes by 24 September 2028 at the latest. Registration fits between the evening of 8 February and the opening of that window.

## History

- 2026-12-23: chosen after P-017.
