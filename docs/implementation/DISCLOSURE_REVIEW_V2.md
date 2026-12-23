# Disclosure review: slice catalog v2

**Decision: approved on 22 December 2026, with both conditions ([Decision](#decision)).**

Prepared on 22 December 2026 for the release approver. It covers the three views that `metrics.json` marks `v2-proposed` ([contracts §12](CONTRACTS.md#12-public-bundle)). Approval is the approver's decision; until it is recorded, the dashboard labels these pages "Proposed view".

The figures come from the public candidate built from the capture of 22 December 2026 (data release `56b37bf3…`). Each count is taken from the exposure ledger (`private/ledger/public_exposure.csv`), where `contributor_count` is the number of distinct facilities behind a cell.

## What the threat model asks

The feeds already publish facility names, addresses, inspector names and per-visit scores. The public bundle must add no establishment-level output, so no rankings, profiles or facility-level predictions, and nothing derived from restricted research data ([§13](CONTRACTS.md#13-disclosure-rules)). D1 needs at least 10 facilities behind every released cell. D2 suppresses a sibling when exactly one child of a released total is suppressed. D4 keeps a suppressed cohort suppressed in every view.

## The three views

| View | Slices | Cells | Released or partial | Suppressed | Smallest released cell |
| --- | --- | --- | --- | --- | --- |
| `place_annual` | Up to 14 places a year, including `OTHER_PLACES` and `NOT_IN_INVENTORY` | 824 | 712 | 112: 56 below the floor and 56 by D2 | 13 facilities |
| `violation_annual` | One countywide slice a year | 240 | 195 | 0; 45 cells have no records | 34 facilities |
| `violation_items_annual` | 110 item slices (form and item number) | 829 | 685 | 144, all below the floor | 10 facilities |

### `place_annual`

- **Published.** Per year and place: facilities inspected, scored visits, mean score and the share below 96. A place is the city on the facility's record in today's inventory.
- **Protection.** Places with fewer than 10 inspected facilities that year are pooled into `OTHER_PLACES`. That pool is always below the floor in this release, so D2 also withholds the smallest named place each year (Rolesville in 2025).
- **Cross-view differencing.** The countywide totals in `score_distribution` minus the released places give only the combined value of the withheld cells. D2 always withholds at least two cells, and the second one has at least 10 facilities. So the difference covers at least 10 facilities and never isolates the pool.
- **Residual risk.** Low. There are no place × facility-type or place × month cells; adding either would need a new review. The place reflects today's record, so the view describes where facilities are listed now, not where they were.

### `violation_annual`

- **Published.** Countywide yearly totals: violation rows, violations per visit of listed facilities, outcome codes, form sections, rows that took no points, and how often each field is filled.
- **Protection.** Every metric that is a part of the year's total is checked with its unpublished remainder. No released cell has fewer than 34 facilities.
- **Residual risk.** Negligible for disclosure. The interpretation risk is larger. The violations feed keeps records only for facilities still on the county's list (§5, Violation retention), so the per-visit ratio is counted over listed facilities, and the dashboard says so on the chart.

### `violation_items_annual`

- **Published.** Per year, the violation rows on each item of the state inspection form, keyed by the form in use (54 items until 30 September 2021, 56 since). Labels are the form's own item wording.
- **Protection.** 144 item-years below 10 facilities are withheld. Several items are withheld every year, so D2 never has to add a sibling. Rows without an item number act as the unpublished remainder.
- **Residual risk.** Low. An item cited at few facilities is exactly the case the floor withholds. The item text is generic form language and names no establishment.

## Recommendation

Approve all three views as catalog v2, with two conditions:

1. Keep the "facilities still on the county's list" wording wherever violations per visit appears.
2. Review again before adding any cross-tabulation, such as place by type, place by month or item by place, or a facility-level field.

On approval, change `CATALOG` in `src/wake_inspections/public.py` from `v2-proposed` to `v2` for these views, rebuild, and publish the next bundle with a human approval file.

## Decision

Approved by the release approver, Yahia Zagad, on 22 December 2026, with both conditions.

- `CATALOG` in `src/wake_inspections/public.py` now marks `place_annual`, `violation_annual` and `violation_items_annual` as `v2`, and the dashboard no longer labels their pages "Proposed view".
- Condition 1: the violations-per-visit tile, the chart and the metric's definition in `metrics.json` all say that the figure counts facilities still on the county's list. `tests/test_dashboard.py` and `tests/test_public.py` check this.
- Condition 2 is recorded in [contracts §12](CONTRACTS.md#12-public-bundle) and next to `CATALOG`.
- The bundle published before the decision keeps its `v2-proposed` marks. The change reaches the dashboard with the next bundle published with a human approval file.
