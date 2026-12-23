"""Public bundle, disclosure, publication, rollback and status (CONTRACTS sections 12-14)."""

from __future__ import annotations

import os
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from .approvals import archive_approval, check_approval, load_approval
from .catalog import Catalog
from .disclosure import FLOOR, changed_contributors, complement, consistent, delta_allowed, floor_status
from .errors import EXIT_INTEGRITY, CommandError, usage
from .hooks import Hooks
from .release import verify_folder
from .util import (
    canonical,
    connect,
    csv_bytes,
    fsync_dir,
    month_bounds,
    parse_utc,
    quantize,
    read_csv_dicts,
    read_json,
    sha256_bytes,
    sha256_file,
    sql_quote,
    write_bytes_atomic,
    write_json_atomic,
    write_parquet,
)
from .workspace import RunReceipt, Workspace, WriterLock, check_release_id, internal_failure

VIEW_COLUMNS = [
    "metric_id",
    "slice_id",
    "period_start",
    "period_end",
    "visit_type",
    "facility_type",
    "value",
    "numerator",
    "denominator",
    "interval_low",
    "interval_high",
    "value_status",
    "data_release_id",
]
LEDGER_COLUMNS = [
    "public_release_id",
    "view",
    "metric_id",
    "slice_id",
    "period_start",
    "cell_key",
    "value",
    "value_status",
    "contributor_count",
    "contributors_digest",
    "published_at_utc",
]
DISCLOSURE_POLICY = "disclosure-1"
VIEWS = (
    "inspection_monthly",
    "score_distribution",
    "facility_type_annual",
    "source_reliability",
    "research_summary",
    "place_annual",
    "violation_annual",
    "violation_items_annual",
)
METRIC_VERSIONS = {view: 1 for view in VIEWS}
# Slice catalog status per view. v1 is the catalog in the plan. The v2 views pass the same automatic disclosure rules
# (D1-D4) and were approved after a person's disclosure review on 22 December 2026, on two conditions
# (docs/implementation/DISCLOSURE_REVIEW_V2.md): wherever violations per visit appears, it says that it counts
# facilities still on the county's list; and a cross-tabulation or a facility-level field needs a new review first.
# Bundles built before the approval mark these views "v2-proposed", and the dashboard labels them "Proposed view".
CATALOG = {view: "v1" for view in VIEWS[:5]} | {view: "v2" for view in VIEWS[5:]}
NOT_LISTED = "NOT_IN_INVENTORY"
# The state inspection form was renumbered. Measured on the live capture of 22 December 2026: violation rows dated
# before 1 October 2021 use a 54-item form and rows from that day a 56-item form, and within each form every item
# number carries one description. The 56-item form inserted items 2 and 5; the other items moved down by one or two
# places. An item number is therefore only comparable within one form, and item slices carry the form's name.
FORM_SWITCH = "2021-10-01"
FORMS = {
    "form54": {
        "first_day": None,
        "last_day": "2021-09-30",
        "risk_factor_items": [1, 27],
        "good_retail_items": [28, 54],
        "added_items": [],
    },
    "form56": {
        "first_day": FORM_SWITCH,
        "last_day": None,
        "risk_factor_items": [1, 29],
        "good_retail_items": [30, 56],
        "added_items": [2, 5],
    },
}
OUTCOMES = {"CDI": "outcome_corrected", "R": "outcome_repeat", "VR": "outcome_verification"}
BANDS = [
    ("band_lt_80", "<80", None, 80),
    ("band_80_lt_90", "80–<90", 80, 90),
    ("band_90_lt_93", "90–<93", 90, 93),
    ("band_93_lt_96", "93–<96", 93, 96),
    ("band_96_lt_98", "96–<98", 96, 98),
    ("band_98_to_100", "98–100", 98, None),
]
METRICS = {
    "recorded_visits": "Recorded visits: every inspection row in the period, scored or not",
    "scored_visits": "Scored visits: visits with a valid score between 0 and 100",
    "mean_score": "Mean score of scored visits (numerator: score sum, denominator: scored visits)",
    **{band: f"Scored visits with a score in the left-closed band {label}" for band, label, _, _ in BANDS},
    "last_accepted_at_utc": "When the latest accepted capture of the source was received",
    "latest_event_date": "Latest event date in the accepted capture",
    "completeness_level": "CORROBORATED (count-checked) or STRUCTURAL_ONLY",
    "record_count": "Accepted rows in the capture",
    "eligible_facilities": "Eligible facility-origins in the study cohort",
    "scored_facilities": "Eligible facility-origins with a sealed prediction",
    "labelled_facilities": "Facility-origins with an observed outcome",
    "no_visit_facilities": "Facility-origins with no routine visit in the horizon, or a confirmed exit",
    "unresolved_facilities": "Facility-origins whose outcome could not be resolved (order, identity, withdrawal, score "
    "or a coverage gap)",
    "follow_up_coverage": "Labelled facility-origins divided by eligible facility-origins",
    "brier_candidate": "Brier loss of the candidate model (development evaluation)",
    "brier_baseline": "Brier loss of the baseline model",
    "brier_skill": "Brier skill of the candidate against the baseline, with a facility-cluster bootstrap interval",
    "calibration_gap": "Mean predicted probability minus observed rate",
    "prospective_status": "Study stage: retrospective development, prospective pending or prospective",
    "count_before": "Feature count the source reported just before the capture",
    "count_after": "Feature count the source reported just after the capture",
    "facilities_inspected": "Distinct facilities with a scored visit in the period",
    "share_below_96": "Share of scored visits that scored below 96 (numerator: visits below 96, denominator: scored "
    "visits)",
    "violation_rows": "Violation rows recorded in the period",
    "violations_per_listed_visit": "Violation rows divided by scored visits, both counted over facilities still on the "
    "county's list (the release's latest inventory), because the violations feed keeps records only for them",
    "outcome_corrected": "Violation rows marked CDI: corrected during the inspection",
    "outcome_repeat": "Violation rows marked R: a repeat of an earlier violation",
    "outcome_verification": "Violation rows marked VR: a verification visit is required",
    "outcome_other": "Violation rows with another outcome code",
    "outcome_missing": "Violation rows with no outcome code",
    "section_risk_factor": "Violation rows on the form's foodborne illness risk factor and intervention items: 1 to 27 "
    "on the 54-item form used until 30 September 2021, 1 to 29 on the 56-item form used since",
    "section_good_retail": "Violation rows on the form's good retail practice items: 28 to 54 on the 54-item form, 30 to "
    "56 on the 56-item form",
    "section_unknown": "Violation rows with no form item number",
    "zero_point_rows": "Violation rows that took no points off the score",
    "filled_form_item": "Violation rows with a form item number",
    "filled_code": "Violation rows with a violation code",
    "filled_outcome": "Violation rows with an outcome code",
    "filled_severity": "Violation rows with a severity",
    "filled_cdc_risk_factor": "Violation rows with a CDC risk factor other than Not Provided",
}


@dataclass
class Cell:
    view: str
    metric_id: str
    slice_id: str
    period_start: str
    period_end: str
    data_release_id: str
    value: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    interval_low: str | None = None
    interval_high: str | None = None
    status: str = "released"
    cohort: str = ""
    kind: str = "descriptive"
    partial: bool = False
    visit_type: str = ""
    facility_type: str = ""
    label: str = ""
    contributions: dict[str, int] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.view}|{self.slice_id}|{self.metric_id}|{self.period_start}"

    def row(self) -> dict:
        blank = self.status == "suppressed"
        return {
            "metric_id": self.metric_id,
            "slice_id": self.slice_id,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "visit_type": self.visit_type,
            "facility_type": self.facility_type,
            "value": None if blank else self.value,
            "numerator": None if blank else self.numerator,
            "denominator": None if blank else self.denominator,
            "interval_low": None if blank else self.interval_low,
            "interval_high": None if blank else self.interval_high,
            "value_status": self.status,
            "data_release_id": self.data_release_id,
        }


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_") or "UNNAMED"


# ----------------------------------------------------------------------------- reading a private release


def release_facts(folder: Path) -> list[dict]:
    con = connect()
    try:
        rows = con.execute(
            "SELECT facility_id, CAST(inspection_date AS VARCHAR), visit_type, CAST(score AS VARCHAR), score_status "
            f"FROM read_parquet({sql_quote(str(folder / 'tables' / 'fact_inspection.parquet'))})"
        ).fetchall()
    finally:
        con.close()
    return [
        {
            "facility_id": f,
            "date": d,
            "month": d[:7],
            "year": d[:4],
            "visit_type": t,
            "score": Decimal(s) if s is not None else None,
            "scored": status == "SCORED",
        }
        for f, d, t, s, status in rows
    ]


def release_inventory(folder: Path) -> dict[str, str]:
    con = connect()
    try:
        rows = con.execute(
            "SELECT facility_id, facility_type FROM "
            f"read_parquet({sql_quote(str(folder / 'tables' / 'facility_inventory.parquet'))})"
        ).fetchall()
    finally:
        con.close()
    return {facility: facility_type or "UNSPECIFIED" for facility, facility_type in rows}


def partial_months(folder: Path) -> set[str]:
    return {
        row["event_month"]
        for row in read_csv_dicts(folder / "reports" / "coverage_month.csv")
        if row["source"] == "inspections" and row["status"] == "PARTIAL"
    }


def _count(contributions: dict[str, int], facility: str) -> None:
    contributions[facility] = contributions.get(facility, 0) + 1


# ----------------------------------------------------------------------------- views


def inspection_monthly_cells(facts: list[dict], partial: set[str], release_id: str) -> list[Cell]:
    cells = []
    for month in sorted({row["month"] for row in facts}):
        start, end = month_bounds(month)
        in_month = [row for row in facts if row["month"] == month]
        cohorts = {}
        for kind in ("ALL", "ROUTINE", "FOLLOW_UP"):
            selected = [row for row in in_month if kind == "ALL" or row["visit_type"] == kind]
            recorded, scored = {}, {}
            total = Decimal(0)
            for row in selected:
                _count(recorded, row["facility_id"])
                if row["scored"]:
                    _count(scored, row["facility_id"])
                    total += row["score"]
            cohorts[kind] = (selected, recorded, scored, total)
        statuses = {}
        for cohort_name, index in (("recorded", 1), ("scored", 2)):
            total_status, children = complement(
                len(cohorts["ALL"][index]) or 0, {kind: len(cohorts[kind][index]) for kind in ("ROUTINE", "FOLLOW_UP")}
            )
            if not cohorts["ALL"][index]:
                total_status = "no_records"
            statuses[("ALL", cohort_name)] = total_status
            for kind, status in children.items():
                statuses[(kind, cohort_name)] = status
        for kind in ("ALL", "ROUTINE", "FOLLOW_UP"):
            selected, recorded, scored, total = cohorts[kind]
            n_scored = sum(scored.values())
            base = {
                "view": "inspection_monthly",
                "slice_id": f"county.month.{kind}",
                "period_start": start.isoformat(),
                "period_end": end.isoformat(),
                "data_release_id": release_id,
                "visit_type": kind,
                "partial": month in partial,
            }
            for metric, cohort_name, contributions, value, num, den in (
                ("recorded_visits", "recorded", recorded, str(len(selected)), None, None),
                ("scored_visits", "scored", scored, str(n_scored), None, None),
                (
                    "mean_score",
                    "scored",
                    scored,
                    quantize(total / n_scored, "0.0001") if n_scored else None,
                    quantize(total, "0.01") if n_scored else None,
                    str(n_scored) if n_scored else None,
                ),
            ):
                status = statuses[(kind, cohort_name)] if contributions else "no_records"
                if status == "no_records":
                    value, num, den = ("0" if metric != "mean_score" else None), None, None
                cells.append(
                    Cell(
                        metric_id=metric,
                        value=value,
                        numerator=num,
                        denominator=den,
                        status=status,
                        cohort=f"month|{month}|{kind}|{cohort_name}",
                        contributions=contributions,
                        **base,
                    )
                )
    return cells


def band_of(score: Decimal) -> str:
    for band, _, low, high in BANDS:
        if (low is None or score >= low) and (high is None or score < high):
            return band
    return BANDS[-1][0]


def year_partial(year: str, partial: set[str]) -> bool:
    return any(month.startswith(year + "-") for month in partial)


def score_distribution_cells(facts: list[dict], partial: set[str], release_id: str) -> list[Cell]:
    cells = []
    for year in sorted({row["year"] for row in facts}):
        scored = [row for row in facts if row["year"] == year and row["scored"]]
        total_contrib: dict[str, int] = {}
        bands: dict[str, dict[str, int]] = {band: {} for band, *_ in BANDS}
        for row in scored:
            _count(total_contrib, row["facility_id"])
            _count(bands[band_of(row["score"])], row["facility_id"])
        total_status, child_status = complement(len(total_contrib), {b: len(c) for b, c in bands.items()})
        if not total_contrib:
            total_status = "no_records"
        base = {
            "view": "score_distribution",
            "slice_id": "county.year.band",
            "period_start": f"{year}-01-01",
            "period_end": f"{year}-12-31",
            "data_release_id": release_id,
            "partial": year_partial(year, partial),
        }
        cells.append(
            Cell(
                metric_id="scored_visits",
                value=str(len(scored)),
                status=total_status,
                cohort=f"year|{year}|scored",
                contributions=total_contrib,
                **base,
            )
        )
        for band, *_ in BANDS:
            contributions = bands[band]
            status = child_status[band] if contributions else "no_records"
            cells.append(
                Cell(
                    metric_id=band,
                    value=str(sum(contributions.values())),
                    status=status,
                    cohort=f"year|{year}|{band}",
                    contributions=contributions,
                    **base,
                )
            )
    return cells


def facility_type_cells(facts: list[dict], inventory: dict[str, str], partial: set[str], release_id: str) -> list[Cell]:
    scored = [{**row, "type": inventory.get(row["facility_id"], "NOT_IN_INVENTORY")} for row in facts if row["scored"]]
    years = sorted({row["year"] for row in scored})
    per_type_year: dict[tuple[str, str], set[str]] = {}
    for row in scored:
        per_type_year.setdefault((row["type"], row["year"]), set()).add(row["facility_id"])
    small = {kind for (kind, _), facilities in per_type_year.items() if len(facilities) < FLOOR}
    cells = []
    for year in years:
        groups: dict[str, list[dict]] = {}
        for row in scored:
            if row["year"] == year:
                groups.setdefault("OTHER_TYPES" if row["type"] in small else row["type"], []).append(row)
        contributions = {}
        totals = {}
        for kind, rows in groups.items():
            contributions[kind] = {}
            totals[kind] = sum((row["score"] for row in rows), Decimal(0))
            for row in rows:
                _count(contributions[kind], row["facility_id"])
        all_facilities = {row["facility_id"] for rows in groups.values() for row in rows}
        _, statuses = complement(len(all_facilities), {k: len(c) for k, c in contributions.items()})
        for kind in sorted(groups):
            count = len(groups[kind])
            base = {
                "view": "facility_type_annual",
                "slice_id": f"type.year.{slug(kind)}",
                "period_start": f"{year}-01-01",
                "period_end": f"{year}-12-31",
                "data_release_id": release_id,
                "facility_type": kind,
                "partial": year_partial(year, partial),
            }
            status = statuses[kind]
            cohort = f"type|{year}|{kind}"
            cells.append(
                Cell(
                    metric_id="scored_visits",
                    value=str(count),
                    status=status,
                    cohort=cohort,
                    contributions=contributions[kind],
                    **base,
                )
            )
            cells.append(
                Cell(
                    metric_id="mean_score",
                    value=quantize(totals[kind] / count, "0.0001"),
                    numerator=quantize(totals[kind], "0.01"),
                    denominator=str(count),
                    status=status,
                    cohort=cohort,
                    contributions=contributions[kind],
                    **base,
                )
            )
    return cells


# ----------------------------------------------------------------------------- slice catalog v2


def place_key(city: str | None) -> str:
    """Spellings of one place match once case, spaces and punctuation are ignored (FUQUAY VARINA, Fuquay-Varina)."""
    return re.sub(r"[^A-Z]", "", (city or "").upper())


def release_places(folder: Path) -> dict[str, str]:
    """facility_id -> place: the city on the facility's current record, in its most common spelling."""
    con = connect()
    try:
        rows = con.execute(
            f"SELECT facility_id, city FROM read_parquet({sql_quote(str(folder / 'tables' / 'facility_inventory.parquet'))})"
        ).fetchall()
    finally:
        con.close()
    spellings: dict[str, dict[str, int]] = {}
    for _, city in rows:
        key = place_key(city)
        if key:
            name = " ".join(city.split()).upper()
            spellings.setdefault(key, {})[name] = spellings.setdefault(key, {}).get(name, 0) + 1
    display = {
        key: max(names.items(), key=lambda item: (item[1], item[0]))[0].title() for key, names in spellings.items()
    }
    return {facility: display.get(place_key(city), "UNSPECIFIED") for facility, city in rows}


def place_cells(facts: list[dict], places: dict[str, str], partial: set[str], release_id: str) -> list[Cell]:
    """place_annual: scored visits, facilities, mean score and share below 96 by place and year.

    Each year, places with fewer than FLOOR inspected facilities are pooled into OTHER_PLACES (towns grow, so the
    pooling is decided year by year); D2 then runs across that year's places.
    """
    scored = [{**row, "place": places.get(row["facility_id"], NOT_LISTED)} for row in facts if row["scored"]]
    per_place_year: dict[tuple[str, str], set[str]] = {}
    for row in scored:
        per_place_year.setdefault((row["place"], row["year"]), set()).add(row["facility_id"])
    cells = []
    for year in sorted({row["year"] for row in scored}):
        small = {place for (place, y), facilities in per_place_year.items() if y == year and len(facilities) < FLOOR}
        groups: dict[str, list[dict]] = {}
        for row in scored:
            if row["year"] == year:
                groups.setdefault("OTHER_PLACES" if row["place"] in small else row["place"], []).append(row)
        contributions = {place: {} for place in groups}
        for place, rows in groups.items():
            for row in rows:
                _count(contributions[place], row["facility_id"])
        all_facilities = {row["facility_id"] for rows in groups.values() for row in rows}
        _, statuses = complement(len(all_facilities), {p: len(c) for p, c in contributions.items()})
        for place in sorted(groups):
            rows = groups[place]
            count = len(rows)
            total = sum((row["score"] for row in rows), Decimal(0))
            below = sum(1 for row in rows if row["score"] < 96)
            base = {
                "view": "place_annual",
                "slice_id": f"place.year.{slug(place)}",
                "period_start": f"{year}-01-01",
                "period_end": f"{year}-12-31",
                "data_release_id": release_id,
                "label": place,
                "partial": year_partial(year, partial),
                "status": statuses[place],
                "cohort": f"place|{year}|{place}",
                "contributions": contributions[place],
            }
            cells += [
                Cell(metric_id="facilities_inspected", value=str(len(contributions[place])), **base),
                Cell(metric_id="scored_visits", value=str(count), **base),
                Cell(
                    metric_id="mean_score",
                    value=quantize(total / count, "0.0001"),
                    numerator=quantize(total, "0.01"),
                    denominator=str(count),
                    **base,
                ),
                Cell(
                    metric_id="share_below_96",
                    value=quantize(Decimal(below) / count, "0.000001"),
                    numerator=str(below),
                    denominator=str(count),
                    **base,
                ),
            ]
    return cells


def release_violation_counts(folder: Path) -> tuple[dict, dict[tuple[str, int], str]] | None:
    """Per (year, metric key): facility -> violation rows, and each (form, item)'s most common description.

    None for a release built before violations kept their form item (ClearPlate 0.1): its views stay empty.
    """
    path = sql_quote(str(folder / "tables" / "fact_violation.parquet"))
    con = connect()
    try:
        columns = {row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet({path})").fetchall()}
        if "form_item" not in columns:
            return None
        con.execute(
            f"""CREATE TEMP VIEW v AS SELECT facility_id, CAST(year(violation_date) AS VARCHAR) AS year, form_item,
            CASE WHEN violation_date < DATE '{FORM_SWITCH}' THEN 'form54' ELSE 'form56' END AS form,
            item_text, outcome_code, points, code_status, severity, cdc_risk_factor FROM read_parquet({path})"""
        )

        def last_item(part: str) -> str:
            return (
                "CASE form " + " ".join(f"WHEN '{name}' THEN {spec[part][1]}" for name, spec in FORMS.items()) + " END"
            )

        keys = f"""
            'total' AS k1,
            CASE WHEN outcome_code IS NULL THEN 'outcome_missing'
                 WHEN outcome_code = 'CDI' THEN 'outcome_corrected' WHEN outcome_code = 'R' THEN 'outcome_repeat'
                 WHEN outcome_code = 'VR' THEN 'outcome_verification' ELSE 'outcome_other' END AS k2,
            CASE WHEN form_item IS NULL OR form_item < 1 THEN 'section_unknown'
                 WHEN form_item <= {last_item("risk_factor_items")} THEN 'section_risk_factor'
                 WHEN form_item <= {last_item("good_retail_items")} THEN 'section_good_retail'
                 ELSE 'section_unknown' END AS k3,
            CASE WHEN points = 0 THEN 'zero_point_rows' ELSE 'zero_point_rows!' END AS k4,
            CASE WHEN form_item IS NOT NULL THEN 'filled_form_item' ELSE 'filled_form_item!' END AS k5,
            CASE WHEN code_status = 'KNOWN' THEN 'filled_code' ELSE 'filled_code!' END AS k6,
            CASE WHEN outcome_code IS NOT NULL THEN 'filled_outcome' ELSE 'filled_outcome!' END AS k7,
            CASE WHEN severity IS NOT NULL THEN 'filled_severity' ELSE 'filled_severity!' END AS k8,
            CASE WHEN cdc_risk_factor IS NOT NULL AND lower(cdc_risk_factor) <> 'not provided'
                 THEN 'filled_cdc_risk_factor' ELSE 'filled_cdc_risk_factor!' END AS k9,
            CASE WHEN form_item IS NULL THEN 'item!'
                 ELSE 'item.' || form || '.' || lpad(CAST(form_item AS VARCHAR), 2, '0') END AS k10
        """
        counts: dict[tuple[str, str], dict[str, int]] = {}
        unpivot = " UNION ALL ".join(
            f"SELECT year, k{i} AS key, facility_id, count(*) AS n FROM keyed GROUP BY ALL" for i in range(1, 11)
        )
        for year, key, facility, n in con.execute(
            f"WITH keyed AS (SELECT year, facility_id, {keys} FROM v) {unpivot}"
        ).fetchall():
            counts.setdefault((year, key), {})[facility] = int(n)
        labels = {
            (form, int(item)): text
            for form, item, text in con.execute(
                "SELECT form, form_item, arg_max(item_text, n) FROM (SELECT form, form_item, item_text, count(*) AS n "
                "FROM v WHERE form_item IS NOT NULL AND item_text IS NOT NULL GROUP BY ALL) GROUP BY form, form_item"
            ).fetchall()
        }
    finally:
        con.close()
    return counts, labels


def violation_cells(
    folder: Path, facts: list[dict], partial: set[str], release_id: str, listed: set[str]
) -> list[Cell]:
    """violation_annual (countywide) and violation_items_annual (by form item), with D1 and D2 on every group.

    A metric published as a part of the year's total, such as rows with an outcome code, is checked as a pair with
    its unpublished remainder, so a small remainder cannot be worked out by subtraction.
    """
    found = release_violation_counts(folder)
    if found is None:
        return []
    counts, labels = found
    listed_by_year: dict[str, int] = {}  # scored visits of facilities on the latest inventory
    for row in facts:
        if row["scored"] and row["facility_id"] in listed:
            listed_by_year[row["year"]] = listed_by_year.get(row["year"], 0) + 1
    cells: list[Cell] = []

    def add(
        year: str,
        view: str,
        metric: str,
        members: dict[str, int],
        status: str,
        slice_id: str,
        label: str = "",
        value: str | None = None,
        numerator: str | None = None,
        denominator: str | None = None,
    ) -> None:
        cells.append(
            Cell(
                view=view,
                metric_id=metric,
                slice_id=slice_id,
                period_start=f"{year}-01-01",
                period_end=f"{year}-12-31",
                data_release_id=release_id,
                value=value if value is not None else str(sum(members.values())),
                numerator=numerator,
                denominator=denominator,
                status=status if members else "no_records",
                cohort=f"{view}|{year}|{slice_id}|{metric}",
                partial=year_partial(year, partial),
                label=label,
                contributions=members,
            )
        )

    county = "county.year.violations"
    for year in sorted({year for year, _ in counts}):
        total = counts.get((year, "total"), {})
        total_status, _ = complement(len(total), {})
        add(year, "violation_annual", "violation_rows", total, total_status, county)
        listed_rows = {facility: n for facility, n in total.items() if facility in listed}
        if listed_by_year.get(year) and listed_rows:
            listed_status, _ = complement(len(listed_rows), {})
            add(
                year,
                "violation_annual",
                "violations_per_listed_visit",
                listed_rows,
                listed_status,
                county,
                value=quantize(Decimal(sum(listed_rows.values())) / listed_by_year[year], "0.0001"),
                numerator=str(sum(listed_rows.values())),
                denominator=str(listed_by_year[year]),
            )
        for metrics in (
            ("outcome_corrected", "outcome_repeat", "outcome_verification", "outcome_other", "outcome_missing"),
            ("section_risk_factor", "section_good_retail", "section_unknown"),
        ):
            _, statuses = complement(len(total), {m: len(counts.get((year, m), {})) for m in metrics})
            for metric in metrics:
                add(year, "violation_annual", metric, counts.get((year, metric), {}), statuses[metric], county)
        for metric in (
            "zero_point_rows",
            "filled_form_item",
            "filled_code",
            "filled_outcome",
            "filled_severity",
            "filled_cdc_risk_factor",
        ):
            members = counts.get((year, metric), {})
            _, statuses = complement(
                len(total), {metric: len(members), "rest": len(counts.get((year, metric + "!"), {}))}
            )
            add(year, "violation_annual", metric, members, statuses[metric], county)
        items = {key: members for (y, key), members in counts.items() if y == year and key.startswith("item")}
        _, statuses = complement(len(total), {key: len(members) for key, members in items.items()})
        for key in sorted(k for k in items if k != "item!"):
            _, form, number = key.split(".")
            add(
                year,
                "violation_items_annual",
                "violation_rows",
                items[key],
                statuses[key],
                f"item.year.{form}.{number}",
                label=f"{number} {labels.get((form, int(number)), '')}".strip(),
            )
    return cells


def source_reliability_cells(folder: Path, release_id: str) -> list[Cell]:
    manifest = read_json(folder / "manifest.json")
    reconciliation = {row["source"]: row for row in read_csv_dicts(folder / "reports" / "source_reconciliation.csv")}
    con = connect()
    latest, facilities = {}, {}
    try:
        for source, table, column in (
            ("inspections", "fact_inspection", "inspection_date"),
            ("violations", "fact_violation", "violation_date"),
        ):
            path = sql_quote(str(folder / "tables" / f"{table}.parquet"))
            latest[source] = con.execute(f"SELECT CAST(max({column}) AS VARCHAR) FROM read_parquet({path})").fetchone()[
                0
            ]
            facilities[source] = {
                r[0] for r in con.execute(f"SELECT DISTINCT facility_id FROM read_parquet({path})").fetchall()
            }
        path = sql_quote(str(folder / "tables" / "facility_inventory.parquet"))
        facilities["inventory"] = {
            r[0] for r in con.execute(f"SELECT facility_id FROM read_parquet({path})").fetchall()
        }
        latest["inventory"] = None
    finally:
        con.close()
    cells = []
    for item in manifest["inputs"]:
        source = item["source"]
        received = item["received_at_utc"]
        day = parse_utc(received).date().isoformat()
        contributions = {facility: 1 for facility in facilities[source]}
        status = floor_status(len(contributions))
        base = {
            "view": "source_reliability",
            "slice_id": f"source.{source}",
            "period_start": day,
            "period_end": day,
            "data_release_id": release_id,
            "kind": "metadata",
            "cohort": f"source|{source}",
            "contributions": contributions,
        }
        for metric, value in (
            ("last_accepted_at_utc", received),
            ("latest_event_date", latest[source]),
            ("completeness_level", item.get("completeness_level") or reconciliation[source]["completeness_level"]),
            ("record_count", reconciliation[source]["accepted_rows"]),
            ("count_before", None if item.get("count_before") is None else str(item["count_before"])),
            ("count_after", None if item.get("count_after") is None else str(item["count_after"])),
        ):
            cells.append(
                Cell(metric_id=metric, value=value, status=status if value is not None else "no_records", **base)
            )
    return cells


def research_cells(ws: Workspace, release_id: str) -> list[Cell]:
    """Aggregate study summaries for registered protocols. Facility-level research data never leaves private/."""
    cells = []
    if not ws.research.is_dir():
        return cells
    con = connect()
    try:
        for protocol_dir in sorted(
            p for p in ws.research.iterdir() if (p / "registration.json").is_file() or (p / "evaluations").is_dir()
        ):
            protocol_id = protocol_dir.name
            totals = {"eligible": {}, "scored": {}, "labelled": {}, "no_visit": {}, "unresolved": {}}
            for origin_dir in sorted((protocol_dir / "origins").glob("*")):
                origin = origin_dir.name
                eligibility = origin_dir / "eligibility.parquet"
                if not eligibility.is_file():
                    continue
                eligible = {
                    r[0]: 1
                    for r in con.execute(
                        f"SELECT facility_id FROM read_parquet({sql_quote(str(eligibility))}) WHERE eligible"
                    ).fetchall()
                }
                predictions = origin_dir / "predictions.parquet"
                scored = (
                    {
                        r[0]: 1
                        for r in con.execute(
                            f"SELECT DISTINCT facility_id FROM read_parquet({sql_quote(str(predictions))}) "
                            "WHERE score_status = 'SCORED'"
                        ).fetchall()
                    }
                    if predictions.is_file()
                    else {}
                )
                labels = origin_dir / "labels.parquet"
                labelled, no_visit, unresolved = {}, {}, {}
                if labels.is_file():
                    for facility, status in con.execute(
                        f"SELECT facility_id, status FROM read_parquet({sql_quote(str(labels))})"
                    ).fetchall():
                        group = (
                            labelled
                            if status == "OBSERVED"
                            else (no_visit if status in ("NO_OBSERVED_VISIT", "CONFIRMED_EXIT") else unresolved)
                        )
                        group[facility] = 1
                for name, group in (
                    ("eligible", eligible),
                    ("scored", scored),
                    ("labelled", labelled),
                    ("no_visit", no_visit),
                    ("unresolved", unresolved),
                ):
                    for facility in group:
                        totals[name][facility] = totals[name].get(facility, 0) + 1
                base = {
                    "view": "research_summary",
                    "slice_id": f"research.{protocol_id}.{origin}",
                    "period_start": origin,
                    "period_end": origin,
                    "data_release_id": release_id,
                    "kind": "research",
                    "cohort": f"research|{protocol_id}|{origin}",
                }
                mature = labels.is_file()
                metrics = [("eligible_facilities", eligible)]
                if predictions.is_file():
                    metrics.append(("scored_facilities", scored))
                metrics += [
                    ("labelled_facilities", labelled),
                    ("no_visit_facilities", no_visit),
                    ("unresolved_facilities", unresolved),
                ]
                for metric, group in metrics:
                    pending = metric not in ("eligible_facilities", "scored_facilities") and not mature
                    cells.append(
                        Cell(
                            metric_id=metric,
                            value=None if pending else str(len(group)),
                            status="pending" if pending else floor_status(len(eligible)),
                            contributions=dict(eligible),
                            **base,
                        )
                    )
            evaluation = latest_evaluation(protocol_dir)
            first = min((p.name for p in (protocol_dir / "origins").glob("*")), default=None)
            last = max((p.name for p in (protocol_dir / "origins").glob("*")), default=None)
            if first is None:
                continue
            base = {
                "view": "research_summary",
                "slice_id": f"research.{protocol_id}.all",
                "period_start": first,
                "period_end": last,
                "data_release_id": release_id,
                "kind": "research",
                "cohort": f"research|{protocol_id}|all",
            }
            eligible_all = totals["eligible"]
            matured = bool(totals["labelled"]) or bool(totals["unresolved"])
            coverage = (sum(totals["labelled"].values()) / sum(eligible_all.values())) if eligible_all else None
            cells.append(
                Cell(
                    metric_id="follow_up_coverage",
                    value=f"{coverage:.6f}" if matured and coverage is not None else None,
                    status=floor_status(len(eligible_all)) if matured else "pending",
                    contributions=eligible_all,
                    **base,
                )
            )
            stage = "retrospective_development"
            registration_path = protocol_dir / "registration.json"
            registration = read_json(registration_path) if registration_path.is_file() else {}
            if registration.get("prospective_from"):
                stage = "prospective_pending" if not matured else "prospective"
            cells.append(
                Cell(
                    metric_id="prospective_status",
                    value=stage,
                    status="released",
                    kind="metadata",
                    contributions={},
                    **{k: v for k, v in base.items() if k != "kind"},
                )
            )
            if evaluation:
                metrics, contributors = evaluation
                eval_base = {**base, "contributions": contributors}
                for metric, value, low, high in (
                    ("brier_candidate", metrics.get("brier_candidate"), None, None),
                    ("brier_baseline", metrics.get("brier_baseline"), None, None),
                    (
                        "brier_skill",
                        metrics.get("brier_skill"),
                        metrics.get("brier_skill_low"),
                        metrics.get("brier_skill_high"),
                    ),
                    (
                        "calibration_gap",
                        metrics.get("calibration_gap"),
                        metrics.get("calibration_gap_low"),
                        metrics.get("calibration_gap_high"),
                    ),
                ):
                    cells.append(
                        Cell(
                            metric_id=metric,
                            value=None if value is None else f"{value:.6f}",
                            interval_low=None if low is None else f"{low:.6f}",
                            interval_high=None if high is None else f"{high:.6f}",
                            status=floor_status(len(contributors)) if value is not None else "no_records",
                            **eval_base,
                        )
                    )
    finally:
        con.close()
    return cells


def latest_evaluation(protocol_dir: Path) -> tuple[dict, dict[str, int]] | None:
    folders = sorted((protocol_dir / "evaluations").glob("*/metrics.json"), key=lambda p: p.stat().st_mtime)
    if not folders:
        return None
    metrics = read_json(folders[-1])
    rows_path = folders[-1].parent / "rows.parquet"
    contributors: dict[str, int] = {}
    if rows_path.is_file():
        con = connect()
        try:
            for facility, count in con.execute(
                f"SELECT facility_id, count(*) FROM read_parquet({sql_quote(str(rows_path))}) GROUP BY facility_id"
            ).fetchall():
                contributors[facility] = int(count)
        finally:
            con.close()
    return metrics.get("summary", metrics), contributors


# ----------------------------------------------------------------------------- disclosure across views


def apply_partial_and_consistency(cells: list[Cell]) -> None:
    """D4 across every view, then mark released cells of PARTIAL periods as partial."""
    cohort_status = consistent((cell.cohort, cell.status) for cell in cells if cell.cohort)
    for cell in cells:
        if cell.cohort and cohort_status.get(cell.cohort) == "suppressed":
            cell.status = "suppressed"
        if cell.status == "released" and cell.partial:
            cell.status = "partial"


def latest_published(ws: Workspace) -> dict[str, dict]:
    path = ws.ledger / "public_exposure.csv"
    latest: dict[str, dict] = {}
    if path.is_file():
        for row in read_csv_dicts(path):
            if row["cell_key"] not in latest or row["published_at_utc"] >= latest[row["cell_key"]]["published_at_utc"]:
                latest[row["cell_key"]] = row
    return latest


def contribution_index(ws: Workspace, public_release_id: str) -> dict[str, dict[str, int]]:
    path = ws.ledger / "contributions" / f"{public_release_id}.parquet"
    index: dict[str, dict[str, int]] = {}
    if not path.is_file():
        return index
    con = connect()
    try:
        for key, facility, contribution in con.execute(
            f"SELECT cell_key, facility_id, contribution FROM read_parquet({sql_quote(str(path))})"
        ).fetchall():
            index.setdefault(key, {})[facility] = int(contribution)
    finally:
        con.close()
    return index


def apply_differencing(ws: Workspace, cells: list[Cell]) -> list[str]:
    """D3 for research cells: hold the previous value when a change is attributable to fewer than 10 facilities."""
    held = []
    previous = latest_published(ws)
    indexes: dict[str, dict[str, dict[str, int]]] = {}
    for cell in cells:
        if cell.kind != "research" or cell.key not in previous:
            continue
        before = previous[cell.key]
        if (before["value"] or None) == cell.value and before["value_status"] == cell.status:
            continue
        index = indexes.setdefault(before["public_release_id"], contribution_index(ws, before["public_release_id"]))
        changed = changed_contributors(index.get(cell.key, {}), cell.contributions)
        if not delta_allowed("research", changed):
            cell.value = before["value"] or None
            cell.status = before["value_status"]
            cell.data_release_id = previous_release_of(ws, before["public_release_id"]) or cell.data_release_id
            cell.contributions = index.get(cell.key, {})
            held.append(cell.key)
    return held


def previous_release_of(ws: Workspace, public_release_id: str) -> str | None:
    for folder in (ws.public_dir(public_release_id), ws.private / "candidates" / public_release_id):
        if (folder / "manifest.json").is_file():
            return read_json(folder / "manifest.json").get("data_release_id")
    return None


# ----------------------------------------------------------------------------- bundles


def build_cells(ws: Workspace, release_id: str) -> tuple[list[Cell], list[str]]:
    folder = ws.release_dir(release_id)
    facts = release_facts(folder)
    partial = partial_months(folder)
    places = release_places(folder)  # every facility on the release's latest inventory
    cells = (
        inspection_monthly_cells(facts, partial, release_id)
        + score_distribution_cells(facts, partial, release_id)
        + facility_type_cells(facts, release_inventory(folder), partial, release_id)
        + source_reliability_cells(folder, release_id)
        + research_cells(ws, release_id)
        + place_cells(facts, places, partial, release_id)
        + violation_cells(folder, facts, partial, release_id, set(places))
    )
    apply_partial_and_consistency(cells)
    held = apply_differencing(ws, cells)
    return cells, held


def filters_document(cells: list[Cell]) -> dict:
    filters: dict[str, dict] = {}
    for cell in cells:
        view = filters.setdefault(cell.view, {"slices": {}, "metrics": {}})
        label = cell.label or cell.facility_type or cell.visit_type or cell.slice_id
        view["slices"][cell.slice_id] = label
        view["metrics"][cell.metric_id] = METRICS.get(cell.metric_id, cell.metric_id)
    return filters


def stage_candidate(
    ws: Workspace, catalog: Catalog, release_id: str, run_id: str, clock: str, receipt_folder: Path
) -> str:
    """Build a public candidate under private/candidates/<public_release_id>/ (private until approved)."""
    cells, held = build_cells(ws, release_id)
    work = ws.private / "candidates" / f".build-{uuid.uuid4().hex}"
    work.mkdir(parents=True)
    for view in VIEWS:
        rows = [
            cell.row()
            for cell in sorted(
                (c for c in cells if c.view == view), key=lambda c: (c.slice_id, c.metric_id, c.period_start)
            )
        ]
        (work / "csv").mkdir(exist_ok=True)
        (work / "csv" / f"{view}.csv").write_bytes(csv_bytes(VIEW_COLUMNS, rows))
        write_parquet(work / "views" / f"{view}.parquet", {column: "VARCHAR" for column in VIEW_COLUMNS}, rows)
    data_class = read_json(ws.release_dir(release_id) / "manifest.json").get("data_class")
    (work / "metrics.json").write_text(
        _json(
            {
                "catalog": CATALOG,
                "data_class": data_class,
                "definitions": METRICS,
                "forms": FORMS,
                "versions": METRIC_VERSIONS,
            }
        )
    )
    (work / "filters.json").write_text(_json(filters_document(cells)))
    files = {p.relative_to(work).as_posix(): sha256_file(p) for p in sorted(work.rglob("*")) if p.is_file()}
    public_release_id = sha256_bytes(
        canonical(
            {
                "data_release_id": release_id,
                "disclosure_policy": DISCLOSURE_POLICY,
                "files": files,
                "metric_versions": METRIC_VERSIONS,
            }
        )
    )[:32]
    write_json_atomic(
        work / "manifest.json",
        {
            "data_release_id": release_id,
            "disclosure_policy": DISCLOSURE_POLICY,
            "files": files,
            "metric_versions": METRIC_VERSIONS,
            "public_release_id": public_release_id,
            "published_at_utc": None,
            "built_at_utc": clock,
            "built_by_run_id": run_id,
        },
    )
    target = ws.private / "candidates" / public_release_id
    if target.exists():
        shutil.rmtree(work)
    else:
        os.rename(work, target)
    index_path = ws.ledger / "contributions" / f"{public_release_id}.parquet"
    if not index_path.is_file():
        write_parquet(
            index_path,
            {"cell_key": "VARCHAR", "facility_id": "VARCHAR", "contribution": "BIGINT"},
            (
                {"cell_key": cell.key, "facility_id": facility, "contribution": count}
                for cell in cells
                for facility, count in sorted(cell.contributions.items())
            ),
        )
    write_json_atomic(
        ws.private / "candidates" / f"{public_release_id}.cells.json",
        {
            cell.key: {
                "status": cell.status,
                "contributors": len(cell.contributions),
                "digest": contributors_digest(cell.contributions),
                "value": cell.value,
            }
            for cell in cells
        },
    )
    summary = {
        "public_release_id": public_release_id,
        "data_release_id": release_id,
        "cells": len(cells),
        "statuses": _tally(cell.status for cell in cells),
        "held_by_d3": held,
        "floor": FLOOR,
        "policy": DISCLOSURE_POLICY,
    }
    write_json_atomic(receipt_folder / "disclosure.json", summary)
    catalog.stage_public(public_release_id, release_id, run_id, clock)
    return public_release_id


def contributors_digest(contributions: dict[str, int]) -> str:
    return sha256_bytes(canonical(sorted(contributions)))


def _json(value) -> str:
    import json

    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _tally(items) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        out[item] = out.get(item, 0) + 1
    return dict(sorted(out.items()))


def install_public(ws: Workspace, public_release_id: str, published_at: str) -> Path:
    """Copy a verified candidate into public/releases/<id>/ through hidden staging on the public volume."""
    candidate = ws.private / "candidates" / public_release_id
    target = ws.public_dir(public_release_id)
    if target.is_dir() and not verify_folder(target, public_release_id, channel="public"):
        return target
    problems = verify_folder(candidate, public_release_id, channel="public")
    if problems:
        raise CommandError(EXIT_INTEGRITY, "PUBLIC_CANDIDATE_INVALID", "; ".join(problems[:3]))
    hidden = ws.public_releases / f".staging-{uuid.uuid4().hex}"
    shutil.copytree(candidate, hidden)
    manifest = read_json(hidden / "manifest.json")
    manifest["published_at_utc"] = published_at
    write_json_atomic(hidden / "manifest.json", manifest)
    if verify_folder(hidden, public_release_id, channel="public"):
        shutil.rmtree(hidden)
        raise CommandError(EXIT_INTEGRITY, "PUBLIC_CANDIDATE_INVALID", "copy failed verification")
    if target.exists():
        shutil.rmtree(target)
    os.rename(hidden, target)
    fsync_dir(ws.public_releases)
    return target


def swap_public_pointer(ws: Workspace, public_release_id: str, published_at: str) -> None:
    previous = read_json(ws.public_pointer) if ws.public_pointer.is_file() else None
    manifest_path = ws.public_dir(public_release_id) / "manifest.json"
    write_json_atomic(
        ws.public_pointer,
        {
            "generation": (previous["generation"] + 1) if previous else 1,
            "manifest": f"releases/{public_release_id}/manifest.json",
            "manifest_sha256": sha256_file(manifest_path),
            "public_release_id": public_release_id,
            "published_at_utc": published_at,
            "schema_version": 1,
        },
    )


def record_exposure(ws: Workspace, public_release_id: str, published_at: str) -> None:
    """Append every released, partial or held value of the bundle to the exposure ledger."""
    cells = read_json(ws.private / "candidates" / f"{public_release_id}.cells.json")
    path = ws.ledger / "public_exposure.csv"
    existing = read_csv_dicts(path) if path.is_file() else []
    for key, info in sorted(cells.items()):
        view, slice_id, metric_id, period_start = key.split("|", 3)
        existing.append(
            {
                "public_release_id": public_release_id,
                "view": view,
                "metric_id": metric_id,
                "slice_id": slice_id,
                "period_start": period_start,
                "cell_key": key,
                "value": info["value"] if info["status"] != "suppressed" else None,
                "value_status": info["status"],
                "contributor_count": info["contributors"],
                "contributors_digest": info["digest"],
                "published_at_utc": published_at,
            }
        )
    write_bytes_atomic(path, csv_bytes(LEDGER_COLUMNS, existing))


def publish_candidate(
    ws: Workspace, catalog: Catalog, public_release_id: str, approval: dict, clock: str, fixture_profile: bool
) -> str:
    check_approval(
        approval,
        "public",
        public_release_id,
        fixture_profile=fixture_profile,
        expected_previous_id=ws.current_public_id(),
    )
    if catalog.public_state(public_release_id) is None:
        raise CommandError(EXIT_INTEGRITY, "PUBLIC_CANDIDATE_UNKNOWN", f"no staged candidate {public_release_id}")
    install_public(ws, public_release_id, clock)
    swap_public_pointer(ws, public_release_id, clock)
    record_exposure(ws, public_release_id, clock)
    catalog.activate_public(public_release_id, clock, approval["approval_id"])
    return public_release_id


def fixture_approval(ws: Workspace, public_release_id: str, clock: str, receipt_folder: Path) -> dict:
    disclosure = receipt_folder / "disclosure.json"
    approval = {
        "approval_id": f"fixture-{public_release_id[:12]}",
        "approved_at_utc": clock,
        "approver": "fixture profile",
        "candidate_id": public_release_id,
        "channel": "public",
        "evidence": {
            "disclosure_receipt_sha256": sha256_file(disclosure) if disclosure.is_file() else None,
            "verify_receipt_sha256": None,
        },
        "expected_previous_id": ws.current_public_id(),
        "kind": "fixture",
        "rollback_target": None,
        "schema_version": 1,
        "scope": ["descriptive"],
    }
    write_json_atomic(receipt_folder / "fixture_approval.json", approval)
    return approval


def stage_and_maybe_publish(
    ws: Workspace, catalog: Catalog, receipt: RunReceipt, release_id: str, profile: str, clock: str
) -> str | None:
    """Every profile stages a candidate; only the fixture profile publishes it, with a generated approval."""
    candidate = stage_candidate(ws, catalog, release_id, receipt.run_id, clock, receipt.folder)
    if profile != "fixture":
        return None
    if ws.current_public_id() == candidate:
        return candidate
    approval = fixture_approval(ws, candidate, clock, receipt.folder)
    return publish_candidate(ws, catalog, candidate, approval, clock, fixture_profile=True)


# ----------------------------------------------------------------------------- status


def update_status(ws: Workspace, catalog: Catalog, clock: str, attempt_ok: bool) -> None:
    """public/status.json: freshness of the active bundle, the last attempt and the last good release."""
    if not ws.public_pointer.is_file():
        return
    pointer = read_json(ws.public_pointer)
    manifest = read_json(ws.public / pointer["manifest"])
    release_dir = ws.release_dir(manifest["data_release_id"])
    inputs = read_json(release_dir / "manifest.json").get("inputs", []) if release_dir.is_dir() else []
    vintage = max((item["received_at_utc"] for item in inputs), default=pointer["published_at_utc"])
    stale = parse_utc(clock) - parse_utc(vintage) > timedelta(days=14)
    structural = any(item.get("corroboration_method") == "none" for item in inputs)
    if not attempt_ok:
        status, warning = "FAILED", "SOURCE_REFRESH_FAILED"
    elif stale:
        status, warning = "STALE", "SOURCE_STALE"
    else:
        status, warning = "OK", "STRUCTURAL_ONLY_INPUT" if structural else "NONE"
    write_json_atomic(
        ws.status_path,
        {
            "data_vintage_utc": vintage,
            "last_attempt_at_utc": clock,
            "last_attempt_status": status,
            "last_good_at_utc": pointer["published_at_utc"],
            "last_good_public_release_id": pointer["public_release_id"],
            "schema_version": 1,
            "warning": warning,
        },
    )


# ----------------------------------------------------------------------------- commands


def _locked_command(ws: Workspace, command: str, hooks: Hooks):
    receipt = RunReceipt(ws, command, None, hooks, hooks.now())
    lock = WriterLock(ws)
    if not lock.acquire():
        raise receipt.skipped_busy()
    catalog = Catalog(ws.catalog_path, ws.staging(receipt.run_id) / "tmp")
    receipt["run_seq"] = catalog.register_run(receipt.run_id, command, None, receipt["started_at_utc"])
    receipt.write()
    receipt["private_pointer_before"] = receipt["private_pointer_after"] = ws.current_release_id()
    receipt["public_pointer_before"] = receipt["public_pointer_after"] = ws.current_public_id()
    return receipt, lock, catalog


def publish_command(workspace: str, candidate: str, approval_path: str) -> int:
    hooks = Hooks.from_env()
    ws = Workspace.open(workspace, must_exist=True)
    check_release_id(candidate)
    approval, digest = load_approval(approval_path)
    receipt, lock, catalog = _locked_command(ws, "publish", hooks)
    try:
        archive_approval(receipt.folder, approval_path, digest)
        clock = receipt["started_at_utc"]
        publish_candidate(ws, catalog, candidate, approval, clock, fixture_profile=False)
        receipt["public_pointer_after"] = candidate
        update_status(ws, catalog, clock, attempt_ok=True)
        return receipt.finish("COMPLETED", 0)
    except CommandError as error:
        receipt.finish("FAILED", error.exit_code, error.reason_code)
        raise
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        raise internal_failure(receipt, error) from error
    finally:
        catalog.close()
        lock.release()


def rollback_command(workspace: str, channel: str, release: str, approval_path: str) -> int:
    hooks = Hooks.from_env()
    if channel != "public":
        raise usage("rollback supports --channel public only")
    ws = Workspace.open(workspace, must_exist=True)
    check_release_id(release)
    approval, digest = load_approval(approval_path)
    receipt, lock, catalog = _locked_command(ws, "rollback", hooks)
    try:
        archive_approval(receipt.folder, approval_path, digest)
        clock = receipt["started_at_utc"]
        current = ws.current_public_id()
        check_approval(approval, "public", release, expected_previous_id=current, rollback_target=release)
        target = ws.public_dir(release)
        if release == current or not target.is_dir():
            raise CommandError(EXIT_INTEGRITY, "ROLLBACK_TARGET_INVALID", f"{release} is not an earlier bundle")
        problems = verify_folder(target, release, channel="public")
        if problems:
            raise CommandError(EXIT_INTEGRITY, "ROLLBACK_TARGET_INVALID", "; ".join(problems[:3]))
        blocked = rollback_disclosure_problems(ws, release)
        if blocked:
            raise CommandError(EXIT_INTEGRITY, "ROLLBACK_DISCLOSURE_BLOCKED", "; ".join(blocked[:3]))
        swap_public_pointer(ws, release, clock)
        record_exposure(ws, release, clock)
        catalog.activate_public(release, clock, approval["approval_id"], previous_state="ROLLED_BACK")
        receipt["public_pointer_after"] = release
        update_status(ws, catalog, clock, attempt_ok=True)
        return receipt.finish("COMPLETED", 0)
    except CommandError as error:
        receipt.finish("FAILED", error.exit_code, error.reason_code)
        raise
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        raise internal_failure(receipt, error) from error
    finally:
        catalog.close()
        lock.release()


def rollback_disclosure_problems(ws: Workspace, release: str) -> list[str]:
    """Re-run D1 and D3 for the target bundle's cells against the ledger and its contribution index."""
    problems = []
    cells_path = ws.private / "candidates" / f"{release}.cells.json"
    if not cells_path.is_file():
        return [f"no disclosure record for {release}"]
    cells = read_json(cells_path)
    index = contribution_index(ws, release)
    previous = latest_published(ws)
    for key, info in cells.items():
        if info["status"] in ("released", "partial") and 0 < info["contributors"] < FLOOR:
            problems.append(f"{key} has {info['contributors']} contributors")
        if not key.startswith("research_summary|") or key not in previous:
            continue
        before = previous[key]
        if (before["value"] or None) == info["value"]:
            continue
        before_index = contribution_index(ws, before["public_release_id"]).get(key, {})
        if not delta_allowed("research", changed_contributors(before_index, index.get(key, {}))):
            problems.append(f"{key} would change by fewer than {FLOOR} facilities")
    return problems
