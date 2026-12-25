# P-023: The dashboard did not credit the county or its licence

| Field | Value |
| --- | --- |
| Status | Closed, 25 December 2026 |
| Part | Dashboard |
| Found | 25 December 2026, while checking the facts for a plain-language guide to the project |
| Guard | `tests/test_dashboard.py::test_real_data_credits_the_county_on_every_page`, `docs/implementation/check_guards.py` |

## Identify

The README credits Wake County's open data portal and the CC BY 4.0 licence, but the dashboard, where the county's data is actually shown, named neither. CC BY 4.0 asks anyone who shares the material, or something made from it, to give credit, link the licence and say whether it was changed. Every page showed figures computed from the county's data without that credit, and without saying that ClearPlate is not the county.

## Diagnose

- The credit arrived on 23 December 2026 with the public repository, as a line in the README ("Credit for the data" in the changelog). It was handled as a duty of the repository.
- Section 9 of the project plan lists what each dashboard page shows and asks for the release behind every figure, but not the credit for the source. So neither the design nor a test asked for it: the page footer names the public and data releases, and the sidebar names the release and the date the data was received.
- A synthetic demo bundle holds no county data, so it must not carry the credit. Each bundle's metrics record its `data_class`: synthetic, archived or observed.

Root cause: the licence's credit was treated as a duty of the repository, not of every place that shows the data, so the dashboard's specification and tests never asked for it.

## Design

- Say in the README that the dashboard shows the county's data: rejected. Visitors to the dashboard do not read the README.
- An "About" page with the credit: rejected. The credit belongs where the data is shown, and a separate page is easy to miss.
- The credit in the sidebar and in the footer of every page, shown only when the data is the county's: chosen. The sidebar links the portal and the licence. The footer also says that the figures are aggregates computed from the data and that ClearPlate is not affiliated with or endorsed by the county.

## Push through

`ui.sidebar_footer()` gains a source line and a licence line, and `ui.credit_note()` writes the footer's credit. `county_data()` in `src/wake_inspections/dashboard/app.py` decides from the bundle's `data_class` whether the data is the county's. Checked in the browser on public release `21e9e445`: the sidebar and the footer of every page show the credit, and both links point to the portal and the licence. Section 9 of the project plan now lists the credit among what every page shows.

## Never again

A test renders every page with a bundle marked as real data. It fails unless the sidebar and the page both link the portal and the licence, and the page says that the figures are computed from the data and that ClearPlate is not affiliated with or endorsed by the county. It also fails if the synthetic demo claims the county's data. `check_guards.py` removes the footer's credit, removes the sidebar's credit and credits synthetic data, and expects the test to fail each time. Lesson: a licence's conditions travel with the data to every place that shows it.
