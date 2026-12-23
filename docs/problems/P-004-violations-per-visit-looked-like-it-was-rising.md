# P-004: Violations per visit looked like it was rising

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Public bundle and dashboard |
| Found | 22 December 2026, by the historical analysis (Step 6) |
| Guard | `tests/test_public.py::test_violation_items_follow_the_form_in_use`, `tests/test_public.py::test_demo_bundle_records_the_catalog_and_lists_the_forms`, `tests/test_dashboard.py::test_reviewed_views_follow_the_disclosure_review` |
| Decision | [D-006](../decisions/D-006-count-violations-over-listed-facilities.md) |

## Identify

The dashboard's "violations per scored visit" rose over the years while scores also rose, which made no sense. The historical analysis then found that 59.7% of the 2013 routine visits that lost points belonged to facilities with no violation record left, against 10.3% in 2025.

## Diagnose

The violations feed keeps records only for facilities on the county's current list: none of its 318,195 rows belongs to a facility missing from the inventory. The inspection feed keeps the visits of facilities that have left (2,720 of 4,616 scored visits in 2013, 627 of 6,167 in 2025). Old visits of facilities that later left the list lost their violation rows, so the ratio counted their visits but not their violations. The same retention explained why the 2024–2025 slice had 1,190 fewer violation rows than the earlier prototype's extract: 1,554 old rows belong to 112 facilities that have left the list. Root cause: the metric combined two feeds without first measuring which facilities each one keeps.

## Design

Keep the metric with a footnote: rejected, because the chart itself would still mislead. Drop the metric: rejected, because the trend over listed facilities is real and useful. Model the missing records: rejected as overengineering for a descriptive view. Count numerator and denominator over the same listed facilities and say so wherever the figure appears: chosen.

## Push through

The metric became `violations_per_listed_visit`: 9.09 in 2013, 7.31 in 2015 and 5.02 in 2025. The disclosure review then made the wording a condition of publishing it, and the dashboard tile, chart and definition carry it.

## Never again

Tests check that a release without listed facilities gives no ratio, that the definition names the county's list, and that the dashboard repeats it. Lesson: before joining two feeds, measure who each keeps and for how long.
