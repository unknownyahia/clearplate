# D-004: Publish aggregates only, with at least 10 facilities in every cell

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | Before 21 December 2026, in the project plan §9 and contracts §12–13 |
| Part | Public bundle and disclosure |
| Revisit when | Before any new public slice, and above all before a cross-tabulation (D-005) |
| Related | [contracts §13](../implementation/CONTRACTS.md#13-disclosure-rules), [disclosure review](../implementation/DISCLOSURE_REVIEW_V2.md) |

## Context

The county's feeds already publish facility names, addresses and per-visit scores. What ClearPlate could add is harm: rankings, profiles, or predictions and labels about named establishments, and research values that can be recovered by comparing releases.

## Decision

Public outputs are aggregate cells only. Rule D1 needs at least 10 distinct facilities a cell, D2 suppresses complementary cells, D3 holds research changes that fewer than 10 facilities would explain, and D4 keeps every view consistent. A person approves every bundle.

## Alternatives

### Facility-level outputs such as rankings or predicted risk

Why not: They would label named establishments with a research model's output, which the threat model rules out.

### A lower floor, such as 5 facilities

Why not: A smaller cell, or its complement, is more likely to point at one facility; 10 is the plan's design choice and is backed by reconstruction tests.

### Differential privacy

Why not: Descriptive cells come from data the county already publishes exactly, so noise would only make them disagree with the source. For research cells, the specific risk is differencing, which rule D3 handles.

## Consequences

Small places, rare categories and research slices are withheld or pooled, and the dashboard shows withheld cells as hatched, never as numbers.

## History

- Before 2026-12-21: set in the project plan and contracts.
- 2026-12-22: applied to catalog v2 (D-005).
