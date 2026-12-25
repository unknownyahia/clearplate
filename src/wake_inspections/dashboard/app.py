"""ClearPlate dashboard (Streamlit). Run with ``wake-inspections dashboard --workspace PATH``.

It reads only public/: the pointer public/current.json selects one approved aggregate bundle, and every number,
chart, table and download on a page comes from that bundle's files. Views that the slice catalog marks as
proposed carry a "Proposed view" label until a person has reviewed them.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, date, datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from wake_inspections.dashboard import data as d
from wake_inspections.dashboard import ui

PAGES = {
    "overview": ":material/space_dashboard: Overview",
    "violations": ":material/assignment: Violation intelligence",
    "geography": ":material/map: Geography",
    "research": ":material/monitoring: Predictive research",
    "reliability": ":material/verified_user: Data reliability",
}
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
# Where each Wake County town sits on the tile map (row, column), roughly as on a map of the county.
TILES = {
    "Wake Forest": (1, 4),
    "Rolesville": (1, 5),
    "Morrisville": (2, 1),
    "Cary": (2, 2),
    "Raleigh": (2, 3),
    "Knightdale": (2, 4),
    "Wendell": (2, 5),
    "Zebulon": (2, 6),
    "Apex": (3, 1),
    "Garner": (3, 3),
    "Holly Springs": (4, 1),
    "Fuquay-Varina": (4, 2),
}
# The earlier prototype's 2024-2025 results, which the first live build reproduced (violations differed);
# reference/prototype-2024-2025/ holds its frozen exports.
ARCHIVE = {"visits": 12403, "mean": 97.09494, "share_below_96": 0.2154, "violations": 55252}
REPO = Path(__file__).resolve().parents[3]
FORM_NAMES = {"form54": "54-item form", "form56": "56-item form"}
SHORT_YEAR = "'’' + slice(datum.value, 2, 4)"  # 2025 -> ’25, so fifteen years fit under a half-width chart


def public_dir() -> Path:
    """--public PATH after Streamlit's `--`, else CLEARPLATE_PUBLIC_DIR, else ./public."""
    args = sys.argv[1:]
    if "--public" in args:
        return Path(args[args.index("--public") + 1])
    return Path(os.environ.get("CLEARPLATE_PUBLIC_DIR", "public"))


# ----------------------------------------------------------------------------- formatting


def fmt_int(value: float | None) -> str:
    return "—" if value is None else f"{value:,.0f}"


def fmt_pct(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value * 100:.{digits}f}%"


def month_name(month: str) -> str:
    return f"{MONTHS[int(month[5:7]) - 1]} {month[:4]}"


def short_month(month: str) -> str:
    name = month_name(month)
    return f"{name[:3]} {month[:4]}"


def day_text(value: date | datetime, year: bool = True) -> str:
    return f"{value.day} {value.strftime('%b')}" + (f" {value.year}" if year else "")


def nice_type(name: str) -> str:
    special = {
        "OTHER_TYPES": "Other types, pooled",
        "NOT_IN_INVENTORY": "Not on today's list",
        "UNSPECIFIED": "Type not recorded",
    }
    if name in special:
        return special[name]
    text = name.split(" - ", 1)[1] if " - " in name else name
    return text[:1].upper() + text[1:].lower()


def nice_place(name: str) -> str:
    return {
        "OTHER_PLACES": "Other places, pooled",
        "NOT_IN_INVENTORY": "Not on today's list",
        "UNSPECIFIED": "Place not recorded",
    }.get(name, name)


def shown(status: str | None) -> bool:
    return status in d.SHOWN


# ----------------------------------------------------------------------------- page frame


def header(bundle: d.Bundle, title: str, chips: list[str], view: str | None, file_label: str) -> None:
    if d.data_class(bundle) == "synthetic":
        chips = [ui.chip("Synthetic demo data", "synthetic"), *chips]
    left, right = st.columns([0.78, 0.22], vertical_alignment="bottom")
    left.html(ui.page_header(title, chips))
    if view and bundle.csv_bytes.get(view):
        right.download_button(
            "Download data",
            bundle.csv_bytes[view],
            file_name=f"clearplate-{file_label}-{bundle.public_release_id[:8]}.csv",
            mime="text/csv",
            icon=":material/download:",
            key=f"download-{view}",
            width="stretch",
        )


def freshness_chip(bundle: d.Bundle) -> str:
    status = bundle.status
    if not status:
        return ui.chip("Freshness unknown", "warn")
    if status["last_attempt_status"] == "FAILED":
        return ui.chip("Latest refresh failed · showing the last good release", "error")
    if status["last_attempt_status"] == "STALE" or status["warning"] == "SOURCE_STALE":
        return ui.chip(f"Data may be stale · received {status['data_vintage_utc'][:10]}", "warn")
    if status["warning"] == "STRUCTURAL_ONLY_INPUT":
        return ui.chip("Some sources passed structural checks only", "warn")
    vintage = datetime.fromisoformat(status["data_vintage_utc"].replace("Z", "+00:00"))
    return ui.chip(f"Refresh OK · fresh until {day_text(vintage + timedelta(days=14))}", "ok")


def updated_chip(bundle: d.Bundle) -> str:
    latest = d.source_rows(bundle).get("inspections", {}).get("latest_event_date")
    received = (bundle.status or {}).get("data_vintage_utc", "")[:10]
    if not received:
        return ui.chip("Freshness unknown", "warn")
    text = f"Updated {day_text(date.fromisoformat(received))}"
    if latest:
        text += f" · events through {day_text(date.fromisoformat(latest), year=False)}"
    return ui.chip(text, "ok" if (bundle.status or {}).get("last_attempt_status") == "OK" else "warn")


def proposed_chip(bundle: d.Bundle, view: str) -> list[str]:
    if d.catalog(bundle, view) != "v2-proposed":
        return []
    return [ui.chip("Proposed view · awaiting disclosure review", "proposed")]


def county_data(bundle: d.Bundle) -> bool:
    """Synthetic demo data is not the county's, so only real data carries the county's credit (P-023)."""
    return d.data_class(bundle) != "synthetic"


def provenance(bundle: d.Bundle, right: str) -> None:
    left = (
        f'Every figure here comes from public release <span class="cp-mono">{escape(bundle.public_release_id)}'
        f'</span>, built from data release <span class="cp-mono">{escape(bundle.data_release_id)}</span>.'
    )
    if county_data(bundle):
        left += f"<br>{ui.credit_note()}"
    st.html(ui.footer(left, right))


def card(key: str):
    return st.container(key=f"card_{key}")


def bar_chart(
    frame: pd.DataFrame,
    x: str,
    y: str,
    y_title: str,
    y_max: float,
    colors: tuple[str, str, str],
    tooltip: list,
    height: int = 260,
    label_expr: str | None = None,
    y_format: str = ",.0f",
    labels: pd.DataFrame | None = None,
):
    """Bars with rounded tops, a lighter colour for partial periods and a darker one under the pointer."""
    normal, partial, hover_color = colors
    frame = frame.assign(tone=frame["partial"].map({True: "partial", False: "normal"}))
    hover = alt.selection_point(on="pointerover", clear="pointerout", fields=[x], empty=False)
    axis = {
        "title": None,
        "labelAngle": 0,
        "ticks": False,
        "labelPadding": 8,
        "labelColor": ui.MUTED,
        "labelFontSize": 11,
        "domainColor": "#B9C3C0",
    }
    if label_expr:
        axis["labelExpr"] = label_expr
    bars = (
        alt.Chart(frame)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            # in value order, never data order: a chart that gets new rows keeps the old ones first (P-022)
            x=alt.X(f"{x}:O", axis=alt.Axis(**axis), sort="ascending"),
            y=alt.Y(
                f"{y}:Q",
                title=y_title,
                scale=alt.Scale(domain=[0, y_max]),
                axis=alt.Axis(
                    format=y_format,
                    tickCount=5,
                    labelColor=ui.MUTED,
                    labelFontSize=11,
                    titleColor=ui.MUTED,
                    titleFontWeight=500,
                    gridColor="#ECEFED",
                    domain=False,
                    ticks=False,
                ),
            ),
            color=alt.condition(
                hover,
                alt.value(hover_color),
                alt.Color(
                    "tone:N", scale=alt.Scale(domain=["normal", "partial"], range=[normal, partial]), legend=None
                ),
            ),
            tooltip=tooltip,
        )
        .add_params(hover)
    )
    chart = bars
    if labels is not None and not labels.empty:
        text = (
            alt.Chart(labels)
            .mark_text(dy=-8, fontSize=11, fontWeight=600, color=ui.INK)
            .encode(x=alt.X(f"{x}:O", sort="ascending"), y=f"{y}:Q", text="label:N")
        )
        chart = alt.layer(bars, text)
    return (
        chart.properties(height=height, background="transparent").configure_view(strokeWidth=0).configure(font="Inter")
    )


# ----------------------------------------------------------------------------- Overview


def overview_tiles(bundle: d.Bundle, years: list[dict]) -> list[dict]:
    tiles = []
    month = d.latest_complete_month(bundle)
    if month:
        previous = d.same_month_last_year(bundle, month["month"])
        short = short_month(month["month"])
        visits, before = month.get("recorded_visits"), previous and previous.get("recorded_visits")
        note = "No figure for the same month a year earlier"
        if visits is not None and before:
            change = (visits - before) / before
            note = (
                f"{abs(change) * 100:.1f}% {'more' if change >= 0 else 'fewer'} than "
                f"{month_name(previous['month'])} ({before:,.0f})"
            )
        tiles.append({"label": f"Inspection visits, {short}", "value": fmt_int(visits), "note": note})
        mean, mean_before = month.get("mean_score"), previous and previous.get("mean_score")
        note = ""
        if mean is not None and mean_before is not None:
            note = f"{mean - mean_before:+.2f} on {month_name(previous['month'])} ({mean_before:.2f})"
        tiles.append({"label": f"Mean score, {short}", "value": "—" if mean is None else f"{mean:.2f}", "note": note})
    with_share = [row for row in years if row["share_below_96"] is not None]
    if with_share:
        current = with_share[-1]
        earlier = [row for row in with_share if not row["partial"] and row["year"] != current["year"]]
        note = ""
        if earlier:
            last = earlier[-1]
            peak = max(earlier, key=lambda row: row["share_below_96"])
            note = f"{fmt_pct(last['share_below_96'])} in {last['year']}"
            if peak["year"] != last["year"] and peak["share_below_96"] > last["share_below_96"]:
                note += f", down from {fmt_pct(peak['share_below_96'])} in {peak['year']}"
        tiles.append(
            {
                "label": f"Visits below 96, {current['year']}{' so far' if current['partial'] else ''}",
                "value": fmt_pct(current["share_below_96"]),
                "note": note,
                "tone": "amber",
            }
        )
    inventory = d.source_rows(bundle).get("inventory", {})
    tiles.append(
        {
            "label": "Facilities on the county's list",
            "value": fmt_int(d.number(inventory.get("record_count"))),
            "note": "Restaurants, food stands, mobile units and more",
        }
    )
    return tiles


def monthly_card(bundle: d.Bundle) -> None:
    monthly = [m for m in d.monthly_series(bundle, "ALL") if m.get("recorded_visits") is not None]
    top = st.container()  # filled once the period is known; it sits above the controls
    controls = st.container(horizontal=True, gap="small")
    span = (
        controls.segmented_control(
            "Period", ["12 months", "5 years", "All years"], default="5 years", key="span", label_visibility="collapsed"
        )
        or "5 years"
    )
    view = (
        controls.segmented_control(
            "View", ["Chart", "Table"], default="Chart", key="view", label_visibility="collapsed"
        )
        or "Chart"
    )
    count = {"12 months": 12, "5 years": 60}.get(span)
    rows = monthly[-count:] if count else monthly
    if not rows:
        top.html(ui.card_title("Inspection visits per month"))
        st.html(ui.empty_state("No visits in this release", "Monthly figures appear after the first build."))
        return
    top.html(
        ui.card_title(
            "Inspection visits per month",
            f"{short_month(rows[0]['month'])} to {short_month(rows[-1]['month'])} · all visit types",
        )
    )
    frame = pd.DataFrame(
        {
            "month": [r["month"] for r in rows],
            "label": [month_name(r["month"]) for r in rows],
            "visits": [r["recorded_visits"] for r in rows],
            "mean": [r.get("mean_score") for r in rows],
            "partial": [r.get("recorded_visits_status") == "partial" for r in rows],
        }
    )
    if view == "Table":
        table = frame.iloc[::-1][["label", "visits", "mean"]].rename(
            columns={"label": "Month", "visits": "Visits", "mean": "Mean score"}
        )
        st.dataframe(
            table,
            hide_index=True,
            width="stretch",
            height=412,
            column_config={"Mean score": st.column_config.NumberColumn(format="%.2f")},
        )
        return
    if len(rows) > 12:
        label_expr = "slice(datum.value, 5, 7) == '01' ? slice(datum.value, 0, 4) : ''"
    else:
        label_expr = (
            "['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']"
            "[toNumber(slice(datum.value, 5, 7)) - 1]"
        )
    st.altair_chart(
        bar_chart(
            frame,
            "month",
            "visits",
            "Visits",
            max(frame["visits"].max() * 1.12, 10),
            (ui.TEAL, ui.TEAL_LIGHT, ui.TEAL_DARK),
            [
                alt.Tooltip("label:N", title="Month"),
                alt.Tooltip("visits:Q", title="Visits", format=","),
                alt.Tooltip("mean:Q", title="Mean score", format=".2f"),
            ],
            height=300,
            label_expr=label_expr,
        ),
        theme=None,
        width="stretch",
    )
    keys = [(ui.TEAL, "Recorded visits")]
    if frame["partial"].any():
        keys.append((ui.TEAL_LIGHT, f"{month_name(rows[-1]['month'])}: partial month"))
    st.html(ui.legend(keys))


def distribution_card(bundle: d.Bundle, years: list[dict]) -> None:
    scored_years = [row for row in years if row["scored"]]
    complete = [row for row in scored_years if not row["partial"]] or scored_years
    if not complete:
        st.html(ui.card_title("How visits scored"))
        st.html(ui.empty_state("No scored visits yet", "The distribution appears once a year has scored visits."))
        return
    year = complete[-1]["year"]
    cells = {r["metric_id"]: r for r in bundle.rows("score_distribution") if r["period_start"].startswith(year)}
    total = d.number(cells.get("scored_visits", {}).get("value"))
    st.html(ui.card_title(f"How visits scored in {year}", f"{fmt_int(total)} scored visits"))
    order = [
        ("band_98_to_100", "98 to 100", ui.TEAL),
        ("band_96_lt_98", "96 to under 98", ui.TEAL),
        ("band_93_lt_96", "93 to under 96", ui.AMBER),
        ("band_90_lt_93", "90 to under 93", ui.AMBER),
        ("band_80_lt_90", "80 to under 90", ui.AMBER),
        ("band_lt_80", "Below 80", ui.AMBER),
    ]
    values = [d.number(cells[b]["value"]) for b, _, _ in order if b in cells and shown(cells[b]["value_status"])]
    biggest = max([v for v in values if v] or [1])
    rows = []
    for band, name, color in order:
        cell = cells.get(band)
        if not cell or cell["value_status"] == "no_records":
            continue
        value = d.number(cell["value"])
        share = f" · {value / total * 100:.1f}%" if total and value is not None else ""
        rows.append(
            {
                "label": name,
                "figure": f"{fmt_int(value)}{share}",
                "share": (value or 0) / biggest,
                "color": color,
                "withheld": not shown(cell["value_status"]),
            }
        )
    st.html(ui.bar_rows(rows, height=10))
    withheld = any(r["withheld"] for r in rows)
    st.html(
        ui.legend([(ui.TEAL, "96 or above"), (ui.AMBER, "Below 96")] + ([("hatch", "Withheld")] if withheld else []))
    )
    if withheld:
        st.html(
            ui.small_note(
                "A band is withheld when fewer than 10 facilities stand behind it, together with the "
                "neighbour that would let it be worked out from the total."
            )
        )


def decade_card(years: list[dict]) -> None:
    series = [row for row in years if row["share_below_96"] is not None]
    complete = [row for row in series if not row["partial"]]
    subtitle = "Share of scored visits below 96, by year."
    if len(complete) >= 2:
        peak, last = max(complete, key=lambda row: row["share_below_96"]), complete[-1]
        if peak["mean"] is not None and last["mean"] is not None and peak["year"] != last["year"]:
            subtitle += (
                f" The mean score went from {peak['mean']:.2f} in {peak['year']} to {last['mean']:.2f} in "
                f"{last['year']}."
            )
    st.html(ui.card_title("A decade of higher scores" if len(series) >= 8 else "Visits below 96 by year", subtitle))
    if not series:
        st.html(ui.empty_state("No years yet", "Each year appears once it has scored visits."))
        return
    frame = pd.DataFrame(
        {
            "year": [r["year"] for r in series],
            "share": [r["share_below_96"] for r in series],
            "partial": [r["partial"] for r in series],
        }
    )
    named = set()
    if complete:
        named = {complete[0]["year"], max(complete, key=lambda r: r["share_below_96"])["year"], complete[-1]["year"]}
    labels = frame[frame["year"].isin(named)].assign(label=lambda f: (f["share"] * 100).round(1).astype(str) + "%")
    st.altair_chart(
        bar_chart(
            frame,
            "year",
            "share",
            "Below 96",
            max(0.5, frame["share"].max() * 1.15),
            (ui.AMBER, ui.AMBER_LIGHT, ui.AMBER_DARK),
            [alt.Tooltip("year:N", title="Year"), alt.Tooltip("share:Q", title="Below 96", format=".1%")],
            height=240,
            y_format=".0%",
            labels=labels,
            label_expr=SHORT_YEAR,
        ),
        theme=None,
        width="stretch",
    )
    if series[-1]["partial"]:
        st.html(ui.small_note(f"{series[-1]['year']} is still running, so its bar is lighter."))


def types_card(bundle: d.Bundle, years: list[dict]) -> None:
    complete = [row["year"] for row in years if not row["partial"]] or [row["year"] for row in years]
    year = complete[-1] if complete else None
    county_mean = next((row["mean"] for row in years if row["year"] == year), None)
    subtitle = "Mean score on a 95 to 100 scale"
    if county_mean is not None:
        subtitle += f"; the tick marks the county mean, {county_mean:.2f}"
    st.html(ui.card_title(f"By facility type, {year}" if year else "By facility type", subtitle))
    rows = [row for row in d.facility_types(bundle) if row["year"] == year]
    rows.sort(key=lambda r: (r["facility_type"] in ("OTHER_TYPES", "NOT_IN_INVENTORY"), -(r.get("scored_visits") or 0)))
    body = []
    for row in rows:
        ok = shown(row.get("status"))
        mean = row.get("mean_score") if ok else None
        body.append(
            [
                f'<span style="font-weight:500">{escape(nice_type(row["facility_type"]))}</span>',
                f'<span class="cp-num">{fmt_int(row.get("scored_visits")) if ok else "Withheld"}</span>',
                ui.dot_scale(mean, 95, 100, county_mean, "—" if mean is None else f"{mean:.2f}"),
            ]
        )
    if not body:
        st.html(ui.empty_state("No facility types yet", "Types appear once a year has scored visits."))
        return
    st.html(
        ui.table([("Facility type", "42%", "left"), ("Visits", "18%", "right"), ("Mean score", "40%", "left")], body)
    )
    st.html(
        ui.small_note(
            'Types with fewer than 10 facilities are pooled. "Not on today\'s list" covers visits to '
            "facilities that have since closed or left the county's list."
        )
    )


def overview(bundle: d.Bundle) -> None:
    header(bundle, "Overview", [updated_chip(bundle)], "inspection_monthly", "inspection-monthly")
    years = d.years_table(bundle)
    st.html(ui.kpi_row(overview_tiles(bundle, years)))
    left, right = st.columns([0.64, 0.36], gap="medium")
    with left, card("monthly"):
        monthly_card(bundle)
    with right, card("distribution"):
        distribution_card(bundle, years)
    left, right = st.columns(2, gap="medium")
    with left, card("decade"):
        decade_card(years)
    with right, card("types"):
        types_card(bundle, years)
    provenance(bundle, "Cells covering fewer than 10 facilities are withheld.")


# ----------------------------------------------------------------------------- Violation intelligence


def violations(bundle: d.Bundle) -> None:
    header(
        bundle, "Violation intelligence", proposed_chip(bundle, "violation_annual"), "violation_annual", "violations"
    )
    years = [row for row in d.violation_years(bundle) if row.get("violation_rows")]
    if not years:
        st.html(
            ui.empty_state(
                "No violation detail in this release",
                "Violation figures need a release built by ClearPlate 0.2 or later. They appear after the next refresh "
                "that brings in new data.",
            )
        )
        return
    complete = [row for row in years if not row["partial"]] or years
    year = complete[-1]["year"]
    cells = d.violation_year(bundle, year)

    def value(metric: str) -> float | None:
        cell = cells.get(metric)
        return cell["value"] if cell and shown(cell["status"]) else None

    total = value("violation_rows")
    if d.catalog(bundle, "violation_annual") == "v2-proposed":
        st.html(
            ui.notice(
                "This page is designed for the next slice catalog and waits for a disclosure review. Every "
                "figure is a countywide total; nothing here identifies a facility."
            )
        )
    per_visit = value("violations_per_listed_visit")
    earlier = next((row for row in complete if row["year"] == str(int(year) - 10)), complete[0])
    corrected, risk = value("outcome_corrected"), value("section_risk_factor")
    visits = cells.get("violations_per_listed_visit", {}).get("denominator")
    all_items = d.violation_items(bundle, year)
    year_forms = sorted({i["form"] for i in all_items if i["form"]})
    spec = d.forms(bundle).get(year_forms[0], {}) if len(year_forms) == 1 else {}
    if spec:
        risk_range = "{} to {}".format(*spec["risk_factor_items"])
        retail_range = "{} to {}".format(*spec["good_retail_items"])
        risk_note = f"Form items {risk_range} · {fmt_int(risk)} rows"
        legend = [(ui.AMBER, f"Risk-factor items, {risk_range}"), (ui.TEAL, f"Good retail practices, {retail_range}")]
        holds = f"Item 1 to {spec['good_retail_items'][1]} on the state form"
    else:
        risk_note = f"Risk-factor items on either form · {fmt_int(risk)} rows"
        legend = [(ui.AMBER, "Risk-factor items"), (ui.TEAL, "Good retail practices")]
        holds = "Item number on the form in use that day"
    st.html(
        ui.kpi_row(
            [
                {
                    "label": f"Violations recorded, {year}",
                    "value": fmt_int(total),
                    "note": f"Across {fmt_int(visits)} visits to listed facilities" if visits else "",
                },
                {
                    "label": "Violations per visit",
                    "value": "—" if per_visit is None else f"{per_visit:.2f}",
                    "note": (
                        f"{earlier['violations_per_listed_visit']:.2f} in {earlier['year']} · "
                        if earlier.get("violations_per_listed_visit") and earlier["year"] != year
                        else ""
                    )
                    + "facilities still on the county's list",
                },
                {
                    "label": "Corrected during the visit",
                    "value": fmt_pct(corrected / total) if corrected and total else "—",
                    "note": f"{fmt_int(corrected)} rows marked CDI" if corrected else "",
                },
                {
                    "label": "On risk-factor items",
                    "value": fmt_pct(risk / total) if risk and total else "—",
                    "note": risk_note if risk else "",
                    "tone": "amber",
                },
            ]
        )
    )

    left, right = st.columns([0.64, 0.36], gap="medium")
    with left, card("items"):
        items = [i for i in all_items if shown(i["status"])][:10]
        st.html(
            ui.card_title(
                f"Most cited items, {year}",
                f"Share of all {fmt_int(total)} violation rows; colour shows the section of the state inspection form",
                ui.legend(legend),
            )
        )
        if not items:
            st.html(ui.empty_state("No item can be shown", "Every item in this year is withheld or has no records."))
        biggest = max([i["rows"] for i in items] or [1])
        st.html(
            ui.bar_rows(
                [
                    {
                        "tag": f"#{i['item']}",
                        "label": (i["description"] or f"Item {i['item']}")
                        + ("" if spec else f" ({FORM_NAMES.get(i['form'], '')})"),
                        "figure": f"{fmt_int(i['rows'])} · {i['rows'] / total * 100:.1f}%"
                        if total
                        else fmt_int(i["rows"]),
                        "share": i["rows"] / biggest,
                        "color": ui.AMBER if i["section"] == "risk_factor" else ui.TEAL,
                    }
                    for i in items
                ]
            )
        )
        if len(year_forms) > 1:
            st.html(
                ui.small_note(
                    f"The state renumbered its inspection form on 1 October {year}, so this year "
                    "mixes two forms. Each item keeps the number of the form it was recorded on."
                )
            )
    with right:
        with card("outcomes"):
            st.html(ui.card_title("How violations were resolved", f"Outcome code on each {year} violation row"))
            rows = []
            for metric, name in (
                ("outcome_corrected", "Corrected during the visit"),
                ("outcome_repeat", "Repeat of an earlier violation"),
                ("outcome_verification", "Verification visit required"),
                ("outcome_other", "Another outcome code"),
                ("outcome_missing", "No outcome recorded"),
            ):
                cell = cells.get(metric)
                if not cell or cell["status"] == "no_records":
                    continue
                v = cell["value"] if shown(cell["status"]) else None
                rows.append(
                    {
                        "label": name,
                        "figure": f"{fmt_int(v)} · {fmt_pct(v / total)}" if v is not None and total else "",
                        "share": (v or 0) / total if total else 0,
                        "withheld": v is None,
                        "color": ui.GREY if metric == "outcome_missing" else ui.TEAL,
                        "ink": ui.INK_2 if metric == "outcome_missing" else ui.INK,
                    }
                )
            st.html(ui.bar_rows(rows))
        zero = value("zero_point_rows")
        if zero is not None and total:
            st.html(
                ui.dark_callout(
                    fmt_pct(zero / total),
                    f"of {year} violation rows took no points off the score "
                    f"({fmt_int(zero)} rows). A violation count and a score measure different things.",
                )
            )

    left, right = st.columns(2, gap="medium")
    with left, card("pervisit"):
        series = [row for row in years if row.get("violations_per_listed_visit") is not None]
        st.html(
            ui.card_title(
                "Violations per visit",
                "Counted over facilities still on the county's list, because the violations feed keeps records "
                "only for them. Fewer violations are recorded per visit as scores rise.",
            )
        )
        if series:
            frame = pd.DataFrame(
                {
                    "year": [r["year"] for r in series],
                    "per_visit": [r["violations_per_listed_visit"] for r in series],
                    "partial": [r["partial"] for r in series],
                }
            )
            named = {earlier["year"], year, series[-1]["year"]}
            labels = frame[frame["year"].isin(named)].assign(label=lambda f: f["per_visit"].map("{:.2f}".format))
            st.altair_chart(
                bar_chart(
                    frame,
                    "year",
                    "per_visit",
                    "Per visit",
                    max(5.0, frame["per_visit"].max() * 1.12),
                    (ui.TEAL, ui.TEAL_LIGHT, ui.TEAL_DARK),
                    [
                        alt.Tooltip("year:N", title="Year"),
                        alt.Tooltip("per_visit:Q", title="Violations per visit", format=".2f"),
                    ],
                    height=240,
                    y_format=".0f",
                    labels=labels,
                    label_expr=SHORT_YEAR,
                ),
                theme=None,
                width="stretch",
            )
    with right, card("fields"):
        st.html(ui.card_title("What the violation feed fills in", f"Share of {year} rows with each field present"))
        body = []
        for metric, name, what in (
            ("filled_form_item", "Form item", holds),
            ("filled_code", "Violation code", "Food Code section, such as 3-501.16"),
            ("filled_outcome", "Outcome", "CDI, R or VR"),
            ("filled_severity", "Severity", "Priority, Priority Foundation or Core"),
            ("filled_cdc_risk_factor", "CDC risk factor", 'Recorded as "Not Provided"'),
        ):
            cell = cells.get(metric)
            if cell is None:
                continue
            filled = cell["value"] if shown(cell["status"]) else (0.0 if cell["status"] == "no_records" else None)
            share = None if filled is None or not total else filled / total
            body.append(
                [
                    f'<span style="font-weight:500">{escape(name)}</span>',
                    ui.inline_bar(
                        share,
                        ui.TEAL if share is None or share >= 0.5 else ui.AMBER,
                        "Withheld" if share is None else fmt_pct(share),
                    ),
                    f'<span style="color:{ui.INK_2}">{escape(what)}</span>',
                ]
            )
        st.html(ui.table([("Field", "28%", "left"), ("Filled", "32%", "left"), ("What it holds", "40%", "left")], body))
        st.html(
            ui.small_note(
                "Severity and the CDC risk factor are too sparse to chart, so this page groups "
                "violations by form section instead."
            )
        )
    provenance(bundle, "Countywide totals; the same disclosure checks apply to every published cell.")


# ----------------------------------------------------------------------------- Geography


def geography(bundle: d.Bundle) -> None:
    header(bundle, "Geography", proposed_chip(bundle, "place_annual"), "place_annual", "places")
    years = d.place_years(bundle)
    if not years:
        st.html(
            ui.empty_state(
                "No place figures in this release", "Place figures appear in releases built by ClearPlate 0.2 or later."
            )
        )
        return
    partial_years = {r["period_start"][:4] for r in bundle.rows("place_annual") if r["value_status"] == "partial"}
    complete = [y for y in years if y not in partial_years] or years
    st.html(
        ui.notice(
            "Each place is the city on a facility's current record. Each year, places with fewer than 10 "
            "inspected facilities are pooled, and a place is withheld when showing it would reveal the pool."
        )
    )
    left, right = st.columns([0.62, 0.38], gap="medium")
    with left, card("map"):
        top, pick = st.columns([0.66, 0.34], vertical_alignment="top")
        options = list(reversed(years))
        year = pick.selectbox("Year", options, index=options.index(complete[-1]), key="geo-year")
        rows = d.place_table(bundle, year)
        by_name = {row["place"]: row for row in rows}
        top.html(
            ui.card_title(f"Visits scoring below 96, {year}", "Tiles sit roughly where each place is in the county")
        )
        choices = [row["place"] for row in rows if row["place"] in TILES] or [row["place"] for row in rows]
        if not choices:
            st.html(ui.empty_state("No places in this year", "Every place figure for this year is missing."))
            return
        current = st.session_state.get("geo-place")
        selected = current if current in choices else choices[0]
        tiles = [
            {
                "name": name,
                "row": r,
                "col": c,
                "selected": name == selected,
                "share": by_name[name].get("share_below_96") if shown(by_name[name].get("status")) else None,
            }
            for name, (r, c) in TILES.items()
            if name in by_name
        ]
        if tiles:
            st.html(ui.ramp_legend())
            st.html(ui.tile_map(tiles))
        else:
            st.html(ui.small_note("None of this year's places is one of the towns on the county tile map."))
        selected = st.selectbox(
            "Place", choices, index=choices.index(selected), key="geo-place", format_func=nice_place
        )
        row = by_name[selected]
        if shown(row.get("status")):
            st.html(
                f'<div style="display:flex;flex-wrap:wrap;gap:10px 26px;align-items:baseline;font-size:14px;'
                f'color:{ui.INK_2}"><span class="cp-display" style="font-size:20px;font-weight:600;color:{ui.INK}">'
                f'{escape(nice_place(selected))}</span><span class="cp-num"><strong style="color:{ui.INK}">'
                f'{fmt_int(row.get("scored_visits"))}</strong> visits</span><span class="cp-num">'
                f'<strong style="color:{ui.INK}">{fmt_int(row.get("facilities_inspected"))}</strong> facilities</span>'
                f'<span class="cp-num">mean score <strong style="color:{ui.INK}">{row.get("mean_score") or 0:.2f}'
                f'</strong></span><span class="cp-num"><strong style="color:{ui.AMBER_DARK}">'
                f"{fmt_pct(row.get('share_below_96'))}</strong> below 96</span></div>"
            )
        else:
            st.html(
                f'<div style="display:flex;gap:8px;align-items:center;font-size:14px;color:{ui.INK_2}">'
                f"{ui.icon('lock', 14, ui.INK_2)}{escape(nice_place(selected))} is withheld in {escape(year)}.</div>"
            )
    with right:
        ranked = sorted(
            (row for row in rows if row["place"] in TILES and shown(row.get("status"))),
            key=lambda r: r["share_below_96"],
        )
        for key, title, group, tone in (
            ("low", "Fewest visits below 96", ranked[:3], ui.INK),
            ("high", "Most visits below 96", list(reversed(ranked[-3:])), ui.AMBER_DARK),
        ):
            with card(f"rank_{key}"):
                st.html(ui.card_title(title))
                st.html(
                    "".join(
                        '<div style="display:flex;justify-content:space-between;font-size:14px;padding:5px 0">'
                        f'<span>{escape(r["place"])}</span><span class="cp-num" style="font-weight:600;color:{tone}">'
                        f"{fmt_pct(r['share_below_96'])}</span></div>"
                        for r in group
                    )
                    or f'<p style="margin:0;font-size:14px;color:{ui.MUTED}">No town on the map can be shown.</p>'
                )
        smallest = min(ranked, key=lambda r: r.get("scored_visits") or 0, default=None)
        tail = (
            f": {smallest['place']}'s figure rests on {fmt_int(smallest.get('scored_visits'))} visits."
            if smallest
            else "."
        )
        st.html(
            ui.dark_callout(
                "Descriptions, not rankings",
                size=20,
                text="Places differ in their mix of facility types and in who "
                "inspects them. Small places also swing more from year to year" + tail,
            )
        )
    with card("places"):
        st.html(ui.card_title(f"All places, {year}", "Ordered by number of visits; bars run from 0% to 30%"))
        body = []
        for row in rows:
            ok = shown(row.get("status"))
            body.append(
                [
                    f'<span style="font-weight:500">{escape(nice_place(row["place"]))}</span>',
                    f'<span class="cp-num">{fmt_int(row.get("facilities_inspected")) if ok else "—"}</span>',
                    f'<span class="cp-num">{fmt_int(row.get("scored_visits")) if ok else "—"}</span>',
                    f'<span class="cp-num">{row["mean_score"]:.2f}</span>'
                    if ok and row.get("mean_score") is not None
                    else "—",
                    ui.inline_bar(
                        row.get("share_below_96") if ok else None,
                        ui.AMBER,
                        fmt_pct(row.get("share_below_96")) if ok else "Withheld",
                        scale=0.30,
                    ),
                ]
            )
        st.html(
            ui.table(
                [
                    ("Place", "24%", "left"),
                    ("Facilities", "13%", "right"),
                    ("Visits", "12%", "right"),
                    ("Mean score", "13%", "right"),
                    ("Below 96", "38%", "left"),
                ],
                body,
            )
        )
    provenance(bundle, "A place is never shown when fewer than 10 facilities stand behind it.")


# ----------------------------------------------------------------------------- Predictive research


def load_protocol():
    path = REPO / "protocols" / "wake-next-routine-v1.toml"
    if not path.is_file():
        return None
    from wake_inspections.research.protocol import load_protocol as load

    return load(path)


def research(bundle: d.Bundle) -> None:
    protocol = load_protocol()
    found = d.studies(bundle)
    result = next(
        ((pid, s) for pid, s in found.items() if shown(s["summary"].get("brier_skill", {}).get("status"))), None
    )
    # A development result comes from past data and chose the models; only a prospective one answers the study.
    development = result is not None and (
        result[1]["summary"].get("prospective_status", {}).get("value") == "retrospective_development"
    )
    answered = result is not None and not development
    chip = ui.chip("Results available", "ok") if answered else ui.chip("No prospective result yet", "neutral")
    header(bundle, "Predictive research", [chip], "research_summary", "research")
    horizon = protocol.horizon_days if protocol else 180
    threshold = int(protocol.threshold_below) if protocol else 96
    origins = [o for s in found.values() for o in s["origins"].values()]
    flags = [
        protocol is not None,
        any(
            s["summary"].get("prospective_status", {}).get("value") in ("prospective_pending", "prospective")
            for s in found.values()
        ),
        any(shown(o.get("scored_facilities", {}).get("status")) for o in origins),
        any(shown(o.get("labelled_facilities", {}).get("status")) for o in origins),
        answered,
    ]
    first_open = flags.index(False) if False in flags else len(flags)
    titles = [
        ("Protocol written", "wake-next-routine-v1"),
        ("Registered and approved", "Protocol frozen, models signed off"),
        ("Monthly sealed forecasts", "Both models score every eligible facility"),
        ("Outcomes matured", f"{horizon} days plus late records"),
        ("First result", "Brier skill with an interval"),
    ]
    items = [
        {"title": t, "detail": text, "state": "done" if i < first_open else ("next" if i == first_open else "later")}
        for i, (t, text) in enumerate(titles)
    ]
    with st.container(key="dark_hero"):
        st.html(
            ui.study_hero(
                f"Does a facility's inspection history improve the forecast that its next routine "
                f"inspection, within {horizon} days, scores below {threshold}?",
                items,
            )
        )
    if protocol:
        zone = ZoneInfo(protocol.timezone)
        today = datetime.now(UTC).astimezone(zone).date()
        origin = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        _, sealed_by = protocol.scoring_window(origin)
        first, last = protocol.horizon(origin)
        fixed = protocol.evidence_cutoff(origin).astimezone(zone).date()
        lookback = protocol.lookback_start(origin)
        with card("timeline"):
            st.html(
                ui.card_title(
                    "How one forecast month works",
                    f"Example: how a forecast for {day_text(origin)} would work. Times are Eastern; segments are not to scale.",
                )
            )
            sealed_local = sealed_by.astimezone(zone)
            st.html(
                ui.timeline(
                    [
                        (
                            "History used",
                            f"{day_text(lookback)} to {day_text(origin - timedelta(days=1))}",
                            "40",
                            "#E2F3EF",
                            "#0B5A52",
                        ),
                        (
                            "Sealed",
                            f"{day_text(sealed_local, year=False)}, by {sealed_local.strftime('%H:%M')}",
                            "12",
                            ui.INK,
                            "#FFFFFF",
                        ),
                        (
                            "Outcome window",
                            f"{day_text(first, year=False)} to {day_text(last)} · {horizon} days",
                            "34",
                            "#FCE8D6",
                            "#8A3D05",
                        ),
                        ("Late records", f"{protocol.grace_days} days", "14", "hatch", ui.INK),
                    ]
                )
            )
            st.html(
                ui.three_notes(
                    [
                        (
                            "Only the past.",
                            f"Features use inspections dated before {day_text(origin, year=False)} and "
                            "published before the forecast is sealed.",
                        ),
                        (
                            "Sealed once.",
                            "Both models score every eligible facility in one batch; a second run returns the same "
                            "receipt.",
                        ),
                        (
                            f"Fixed on {day_text(fixed)}.",
                            "The label is the first routine score in the window, using only what "
                            "was published by then.",
                        ),
                    ]
                )
            )
    left, right = st.columns(2, gap="medium")
    if protocol:
        with left, card("rules"):
            st.html(
                ui.card_title("Fixed before any result", "From the protocol file; changing one means a new protocol")
            )
            rules = [
                ("Outcome", f"Next routine score below {threshold}, within {horizon} days"),
                (
                    "Who is forecast",
                    f"Facilities with a scored routine visit in the last {protocol.returning_lookback_months} months",
                ),
                ("Comparison", "Brier skill against a trailing-mean baseline"),
                ("Uncertainty", f"{protocol.bootstrap_replicates:,} bootstrap draws, resampling facilities"),
                (
                    "Data gaps",
                    f"More than {protocol.material_gap_days} days without a checked capture leaves the label open",
                ),
            ]
            st.html(
                ui.table(
                    [("Rule", "34%", "left"), ("Setting", "66%", "left")],
                    [[f'<span style="font-weight:500">{escape(a)}</span>', escape(b)] for a, b in rules],
                )
            )
    with right if protocol else left, card("results"):
        if result:
            protocol_id, study = result
            summary = study["summary"]
            tag = (
                ("Synthetic data · illustrative", "synthetic")
                if d.data_class(bundle) == "synthetic"
                else (protocol_id, "neutral")
            )
            title, note = "Results", "Brier score, lower is better"
            if development:
                title = "Development result"
                note = (
                    "Past data in rolling folds, used to choose the models; not the study's answer. "
                    "Brier score, lower is better"
                )
            st.html(ui.card_title(title, note, ui.chip(*tag)))
            candidate = d.number(summary.get("brier_candidate", {}).get("value"))
            baseline = d.number(summary.get("brier_baseline", {}).get("value"))
            scale = max([v for v in (candidate, baseline) if v] or [0.25]) * 1.25
            st.html(
                ui.bar_rows(
                    [
                        {
                            "label": "Baseline",
                            "figure": "—" if baseline is None else f"{baseline:.3f}",
                            "share": (baseline or 0) / scale,
                            "color": ui.INK,
                        },
                        {
                            "label": "Candidate",
                            "figure": "—" if candidate is None else f"{candidate:.3f}",
                            "share": (candidate or 0) / scale,
                            "color": ui.TEAL,
                        },
                    ],
                    height=10,
                )
            )
            skill = summary["brier_skill"]
            interval = ""
            if skill.get("low") and skill.get("high"):
                interval = f", interval {float(skill['low']):+.3f} to {float(skill['high']):+.3f}"
            st.html(
                '<div style="display:flex;flex-wrap:wrap;gap:16px;align-items:baseline;padding-top:16px;'
                f'border-top:1px solid {ui.SOFT}"><span class="cp-num cp-display" style="font-size:30px;'
                f'font-weight:600">{float(skill["value"]):+.3f}</span><span style="flex:1 1 240px;font-size:13px;'
                f'line-height:1.55;color:{ui.INK_2}">Brier skill{" on past data" if development else ""}{interval}. Above '
                "zero means the candidate beat the baseline.</span></div>"
            )
        else:
            st.html(ui.card_title("Results"))
            st.html(
                ui.empty_state(
                    "No result yet",
                    "Results appear here only after each outcome window closes and its "
                    "labels are fixed. Until then, this page shows the protocol and its progress.",
                )
            )
    provenance(bundle, "Facility-level forecasts never leave the private workspace.")


# ----------------------------------------------------------------------------- Data reliability


def prototype_checks(bundle: d.Bundle, years: list[dict]) -> list[tuple[bool, str]] | None:
    pair = [row for row in years if row["year"] in ("2024", "2025") and not row["partial"]]
    if d.data_class(bundle) != "observed" or len(pair) != 2 or any(r["share_below_96"] is None for r in pair):
        return None
    visits = sum(
        m.get("recorded_visits") or 0 for m in d.monthly_series(bundle, "ALL") if m["month"][:4] in ("2024", "2025")
    )
    sums = [
        (float(r["numerator"]), float(r["denominator"]))
        for r in bundle.rows("inspection_monthly", slice_id="county.month.ALL", metric_id="mean_score")
        if r["period_start"][:4] in ("2024", "2025") and r["numerator"] and r["denominator"]
    ]
    mean = sum(a for a, _ in sums) / sum(b for _, b in sums) if sums else None
    share = sum(r["share_below_96"] * r["scored"] for r in pair) / sum(r["scored"] for r in pair)
    checks = [
        (visits == ARCHIVE["visits"], f"{visits:,.0f} visits (prototype: {ARCHIVE['visits']:,})"),
        (
            mean is not None and abs(mean - ARCHIVE["mean"]) < 0.000005,
            f"Mean score {mean:.5f} (prototype: {ARCHIVE['mean']})" if mean is not None else "Mean score unavailable",
        ),
        (
            abs(share - ARCHIVE["share_below_96"]) < 0.00005,
            f"{share * 100:.2f}% of visits below 96 (prototype: 21.54%)",
        ),
    ]
    violations = sum(
        row.get("violation_rows") or 0 for row in d.violation_years(bundle) if row["year"] in ("2024", "2025")
    )
    if violations:
        same = violations == ARCHIVE["violations"]
        checks.append(
            (
                same,
                f"{violations:,.0f} violation rows (prototype: {ARCHIVE['violations']:,})"
                + ("" if same else "; cause not found yet"),
            )
        )
    return checks


def reliability_page(bundle: d.Bundle) -> None:
    header(bundle, "Data reliability", [freshness_chip(bundle)], "source_reliability", "sources")
    rows = d.source_rows(bundle)
    observed = d.data_class(bundle) == "observed"
    cards = []
    for source, name, layer in (
        ("inspections", "Inspections", "Map layer 1"),
        ("violations", "Violations", "Map layer 2"),
        ("inventory", "Restaurants", "Map layer 0"),
    ):
        row = rows.get(source)
        if not row:
            continue
        before, after = row.get("count_before"), row.get("count_after")
        captured = row.get("last_accepted_at_utc") or ""
        latest = row.get("latest_event_date")
        cards.append(
            {
                "name": name,
                "rows": fmt_int(d.number(row.get("record_count"))),
                "level": row.get("completeness_level"),
                "details": [
                    (
                        "County count, before and after",
                        f"{int(before):,} / {int(after):,}" if before and after else "Not recorded",
                    ),
                    (
                        "Captured",
                        f"{day_text(date.fromisoformat(captured[:10]))}, {captured[11:16]} UTC" if captured else "—",
                    ),
                    ("Latest event", day_text(date.fromisoformat(latest)) if latest else "No event dates"),
                    ("Source", layer if observed else "Fixture file"),
                ],
            }
        )
    st.html(ui.source_cards(cards))
    with card("lineage"):
        st.html(
            ui.card_title(
                "Where this page's numbers come from",
                "Each step is hashed, so any figure can be traced back to the bytes the county served",
            )
        )
        published = bundle.manifest.get("published_at_utc") or ""
        st.html(
            ui.lineage(
                [
                    ("1 · Captured", f"{len(rows)} source snapshots", "Stored unchanged"),
                    (
                        "2 · Built",
                        f'Data release <span class="cp-mono" style="font-weight:500">{escape(bundle.data_release_id[:8])}'
                        "</span>",
                        "Private; never shown directly",
                    ),
                    (
                        "3 · Checked and approved",
                        'Public release <span class="cp-mono" style="font-weight:500">'
                        f"{escape(bundle.public_release_id[:8])}</span>",
                        f"Published {day_text(date.fromisoformat(published[:10]))}, {published[11:16]} UTC"
                        if published
                        else "Published",
                    ),
                    ("4 · Shown", "This dashboard", "Reads the public release only"),
                ]
            )
        )
    years = d.years_table(bundle)
    left, right = st.columns([0.55, 0.45], gap="medium")
    with left, card("hub"):
        st.html(
            ui.card_title(
                "Why ClearPlate reads the county's map layers",
                "Measured on 22 December 2026: the download files did not match the county's own counts",
            )
        )
        hub = [("Inspections", 81528, 83080), ("Violations", 315059, 318195), ("Restaurants", 4192, 4191)]
        st.html(
            ui.table(
                [
                    ("Source", "28%", "left"),
                    ("Download file", "24%", "right"),
                    ("Map layer", "22%", "right"),
                    ("Gap", "26%", "right"),
                ],
                [
                    [
                        f'<span style="font-weight:500">{name}</span>',
                        f'<span class="cp-num">{a:,}</span>',
                        f'<span class="cp-num">{b:,}</span>',
                        f'<span class="cp-num" style="color:{ui.AMBER_DARK};font-weight:500">'
                        f"{f'{b - a:,} missing' if b > a else f'{a - b:,} extra'}</span>",
                    ]
                    for name, a, b in hub
                ],
            )
        )
        st.html(
            ui.small_note(
                "The download's inspections stopped on 14 September 2026, and every one of its rows was "
                "in the layer. ClearPlate pages through the layer and counts it before and after each "
                "capture."
            )
        )
    with right, card("prototype"):
        st.html(
            ui.card_title("Checked against the earlier prototype", "2024 to 2025, compared with its frozen results")
        )
        checks = prototype_checks(bundle, years)
        if checks is None:
            st.html(
                ui.empty_state(
                    "Not applicable", "This check runs on observed county data that covers all of 2024 and 2025."
                )
            )
        else:
            st.html(ui.checklist(checks))
    with card("disclosure"):
        counts = d.disclosure_counts(bundle)
        withheld = counts.get("suppressed", 0)
        st.html(
            ui.card_title(
                "What this release withholds",
                f"{sum(counts.values()):,} published cells, by status",
                f'<span class="cp-num cp-display" style="font-size:28px;font-weight:600">{withheld:,} withheld</span>',
            )
        )
        st.html(ui.status_bar(counts))
        st.html(
            ui.small_note(
                "A cell is withheld when fewer than 10 facilities stand behind it, or when showing it "
                "would let someone work out a withheld neighbour."
            )
        )
    provenance(bundle, "A refresh older than 14 days is marked stale.")


# ----------------------------------------------------------------------------- app


def main() -> None:
    st.set_page_config(
        page_title="ClearPlate", page_icon=":material/verified:", layout="wide", initial_sidebar_state="expanded"
    )
    st.html(ui.CSS)
    keys = list(PAGES)
    requested = st.query_params.get("page", "overview")
    with st.sidebar:
        st.html(ui.sidebar_brand())
        page = st.radio(
            "Page",
            keys,
            index=keys.index(requested) if requested in keys else 0,
            format_func=PAGES.get,
            key="page",
            label_visibility="collapsed",
        )
    st.query_params["page"] = page
    try:
        bundle = d.load_bundle(public_dir())
    except d.BundleError as error:
        st.html(ui.page_header(PAGES[page].split(": ", 1)[1], [ui.chip("Nothing to show yet", "warn")]))
        st.html(ui.empty_state("No verified public release", str(error)))
        return
    sources = d.reliability(bundle)
    received = (bundle.status or {}).get("data_vintage_utc", "")[:10]
    with st.sidebar:
        st.html(
            ui.sidebar_footer(
                sum(1 for s in sources if s.get("completeness_level") == "CORROBORATED"),
                len(sources),
                bundle.public_release_id,
                day_text(date.fromisoformat(received)) if received else "unknown",
                credit=county_data(bundle),
            )
        )
    {
        "overview": overview,
        "violations": violations,
        "geography": geography,
        "research": research,
        "reliability": reliability_page,
    }[page](bundle)


main()
