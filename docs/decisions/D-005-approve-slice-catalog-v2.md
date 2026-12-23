# D-005: Approve slice catalog v2 on two conditions

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026, by the release approver, Yahia Zagad |
| Part | Public bundle |
| Revisit when | A cross-tabulation or facility-level field is proposed (condition 2) |
| Related | [Disclosure review](../implementation/DISCLOSURE_REVIEW_V2.md), [P-004](../problems/P-004-violations-per-visit-looked-like-it-was-rising.md) |

## Context

Three new views (places, violation outcomes and form items by year) passed rules D1 to D4 but waited for a person's review, and the dashboard labelled them "Proposed view".

## Decision

Approve all three on two conditions: wherever violations per visit appears it says that it counts facilities still on the county's list, and any cross-tabulation or facility-level field needs a new review first.

## Alternatives

### Keep them proposed

Why not: The review found no released cell below 10 facilities and rated the residual disclosure risk low, so waiting would only withhold useful views.

### Approve without conditions

Why not: The per-visit figure misleads without its population (P-004), and a future cross-tabulation could create small cells the review did not test.

## Consequences

The bundle published on 22 December (`21e9e445…`) marks the views `v2`, and tests check the wording condition.

## History

- 2026-12-22: review written, approved and published.
