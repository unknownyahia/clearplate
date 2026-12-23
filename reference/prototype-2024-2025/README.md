# Earlier prototype: frozen 2024–2025 exports

These two files are unchanged copies of the frozen exports from an earlier prototype that analysed the same Wake County feeds for January 2024 to December 2025. ClearPlate keeps them as an independent regression reference: the historical analysis (`wake-inspections analysis`, section 18 of the [contracts](../../docs/implementation/CONTRACTS.md)) checks that the platform's own releases reproduce them, and the dashboard's Data reliability page shows the same comparison.

| File | Grain | Columns |
| --- | --- | --- |
| `monthly_visits.csv` | One month with inspections, 24 rows | `month`, `inspection_visits`, `scored_visits`, `average_score` |
| `score_distribution.csv` | One recorded score value, 42 rows | `score`, `inspection_visits` |

`manifest.json` records each file's SHA-256, and the analysis refuses a file that does not match it. The prototype is summarised in section 2 of the [project plan](../../PROJECT_PLAN.md#2-earlier-prototype-and-migration); its other files are not part of this repository.
