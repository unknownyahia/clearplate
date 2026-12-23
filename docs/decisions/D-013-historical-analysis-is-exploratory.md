# D-013: Keep the historical analysis exploratory and apart from the registered study

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026 |
| Part | Historical analysis (Step 6) |
| Revisit when | A claim needs confirmation: that takes a new protocol written before the data it tests |
| Related | [contracts §18](../implementation/CONTRACTS.md#18-historical-analysis), `protocols/historical-analysis-v1.toml` |

## Context

Step 6 describes how scores, violations and coverage changed from 2013 to 2025. The plan asks for a versioned protocol before confirmatory analysis and for earlier analyses to be labelled exploratory.

## Decision

The analysis protocol is marked `exploratory`. It uses facility-clustered standard errors, within-facility models, a stable panel and a facility bootstrap, and a separate script re-derives the annual table from the raw rows.

## Alternatives

### Present the trends as findings

Why not: The protocol was written after the data had been seen, so confirmatory claims would overstate them.

### Treat every visit as independent

Why not: Repeated visits to one facility are correlated, so plain standard errors would understate the uncertainty.

## Consequences

The README reports the trends with intervals and labels them exploratory.

## History

- 2026-12-22: protocol written, run on real data and checked against the raw rows.
