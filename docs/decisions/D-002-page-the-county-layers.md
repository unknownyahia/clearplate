# D-002: Capture by paging the county's layers, counted before and after

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026 |
| Part | Capture |
| Revisit when | The county changes its publishing platform, or its downloads start to match the layer counts |
| Related | [P-001](../problems/P-001-hub-downloads-did-not-match-their-layers.md), [contracts §5](../implementation/CONTRACTS.md#5-source-acceptance) |

## Context

The plan captured the county's Hub CSV downloads and corroborated each against its layer's feature count. On the first live capture no download matched its layer (P-001).

## Decision

Each live capture lists every `OBJECTID` of a layer once, fetches the rows as ranges of at most 2,000 IDs, three at a time with retries, and records the layer's count before and after. A source whose count moves is captured once more and then rejected.

## Alternatives

### Keep the Hub downloads

Why not: They are stale copies that cannot pass the count check, so every capture would either be rejected or accepted without corroboration.

### Page by record offset

Why not: Offset pages depend on a stable order and can skip or repeat rows if the layer changes during the pull. A list of IDs fixes the set at the start.

## Consequences

A capture takes about three minutes and 190 MB, depends on the layer's query service, and records what the layers declared in `live_capture.json`.

## History

- 2026-12-22: chosen after the first live capture; the Hub path stays available for comparison.
- 2026-12-23: checked against Esri's query reference in the [related-work review](../RELATED_WORK.md#the-countys-publishing-platform): listing every ID and then fetching subsets of IDs is the documented way to read every row.
