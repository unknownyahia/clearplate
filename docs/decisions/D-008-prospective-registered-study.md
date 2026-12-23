# D-008: A prospective, registered forecast study, from the origin of 1 March 2027

| Field | Value |
| --- | --- |
| Status | Accepted; registration fits between 8 and 27 February 2027 ([D-019](D-019-let-the-code-decide-when-to-register.md)) |
| Decided | Before 21 December 2026 in the project plan §7–8; first origin set on 22 December 2026 |
| Part | Study |
| Revisit when | Only through a new protocol version written before the data it tests |
| Related | [contracts §10–11](../implementation/CONTRACTS.md#10-research-files), [P-005](../problems/P-005-first-forecast-date-was-impossible.md), [P-017](../problems/P-017-the-first-origin-missed-a-gate-b-rule.md) |

## Context

The question is whether a facility's inspection history helps forecast whether its next routine score falls below 96. A forecast is useful only if it could have been made with what was known at the time.

## Decision

Monthly origins, each sealed before it starts from the data then observable. The outcome is the first routine score in the next 180 days below 96, labelled after a 28-day grace period. Brier loss is primary, with skill against a single-feature logistic baseline. The protocol is frozen and registered with an approval before the first prospective origin. On the development data, the chosen tree reached a Brier skill of 0.024 (0.020 to 0.028).

## Alternatives

### Evaluate on past data only

Why not: Past data cannot show that a forecast would have been available in time, given publication delays and corrections, and choices made after seeing the data can fit the past.

### A ranking metric as the primary measure

Why not: The study estimates probabilities. A proper scoring rule such as the Brier score rewards calibration, and average precision is still reported beside it.

### First origin 1 January 2027

Why not: Impossible without visit history (P-005).

### First origin 1 February 2027

Why not: Only six of the eight weekly captures that Gate B asks for would exist before its scoring window (P-017).

## Consequences

The first prospective results mature after the evidence cutoff of 25 September 2027.

## History

- Before 2026-12-21: designed in the project plan.
- 2026-12-22: development evaluation 2026-12-22-4e93468e192c; first origin moved to 1 February 2027.
- 2026-12-23: first origin moved to 1 March 2027, and registration now checks its own preconditions (P-017, D-019).
