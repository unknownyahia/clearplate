# D-006: Count violations per visit over facilities still on the county's list

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026 |
| Part | Public bundle |
| Revisit when | The county starts keeping violation records for facilities that leave its list |
| Related | [P-004](../problems/P-004-violations-per-visit-looked-like-it-was-rising.md) |

## Context

The violations feed drops the records of facilities that leave the county's list, while the inspection feed keeps their visits (P-004).

## Decision

`violations_per_listed_visit` counts violation rows and scored visits over the same listed facilities, and says so wherever it appears.

## Alternatives

### Count over all scored visits

Why not: Early years would include visits whose violations were deleted, so the ratio would be biased downward exactly where facilities have left.

### Drop the metric

Why not: The trend among listed facilities is real and useful.

### Model the missing records

Why not: Overengineering for a descriptive view, and it would add assumptions that no data can check.

## Consequences

The figure describes facilities that are still operating, which the label states.

## History

- 2026-12-22: metric renamed and redefined.
