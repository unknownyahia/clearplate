# P-022: Widening the period put the monthly chart's years out of order

| Field | Value |
| --- | --- |
| Status | Closed, 24 December 2026 |
| Part | Dashboard |
| Found | 24 December 2026, while recording the README walkthrough |
| Guard | `tests/test_dashboard.py::test_charts_order_their_axis_by_value`, `docs/implementation/check_guards.py` |

## Identify

On the Overview page, choosing "All years" on the monthly visits chart after the default "5 years" drew the axis as 2022 to 2026, then 2013 to 2021. The five years already on the chart stayed at the left and the months from September 2012 to December 2021 came after them, so anyone who widened the period saw the last five years before the first nine. It showed in the walkthrough's frames, not in a test: the tests checked that each page renders, not what a chart shows after a control changes it.

## Diagnose

- Reproduced in a browser with the public release `21e9e445`: load the Overview and choose "All years". Before the fix the axis started at 2022. The chart element on the page was the same before and after the switch, so the chart was updated in place, not drawn again.
- Going through "12 months" first did not show it. The 12-month chart labels its axis with month names, so its settings differ and it is drawn afresh. Only a switch between two periods with the same settings, 5 years and All years, updates the chart in place.
- `bar_chart` told Vega-Lite to keep the axis in the order of the data (`sort=None`). Drawn afresh, the data is in date order and the axis is right. Updated in place, the chart kept the months it already had where they were and put the new ones after them.

Root cause: the axis took its order from the order the rows arrived in, not from the dates they hold.

## Design

- Draw the chart again for each period, with a key that changes with the period: rejected. It fixes this one chart and keeps the cause, so any other chart whose rows change could repeat the mistake.
- Use a time axis instead of categories: rejected. The bars would need set widths, and the rules that put a year under each January are written for the month text.
- Sort the axis by its values: chosen. Months (`2024-02`) and years sort in date order as text, so the order no longer depends on how the rows arrive. The value labels drawn over the bars share the axis and get the same sort.

## Push through

`bar_chart` in `src/wake_inspections/dashboard/app.py` sorts the axis ascending for the bars and for their labels; the monthly, decade and violations-per-visit charts all use it. In the browser, the same switch now draws September 2012 to December 2026 in order. The README walkthrough was recorded after the change.

## Never again

A test reads every bar chart on the Overview and Violation intelligence pages and fails unless the axis of the bars and of their labels is sorted by value. It also fails if no chart with labels was drawn, so the labels cannot go unchecked. `check_guards.py` puts `sort=None` back in each of the two places and expects the test to fail both times. Lesson: an axis that shows time is ordered by time, never by the order the rows arrive in.
