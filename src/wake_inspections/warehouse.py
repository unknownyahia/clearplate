"""Private tables and the five reports of a release (CONTRACTS section 9)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .history import event_key, identity_status
from .sources import Dispositions
from .util import SOURCES, local_month, next_month, parse_utc, quantize, write_csv, write_parquet

REPORT_HEADERS = {
    "inspection_monthly": [
        "month",
        "visit_type",
        "recorded_visits",
        "scored_visits",
        "unscored_visits",
        "score_sum",
        "mean_score",
        "distinct_facilities",
        "coverage_status",
    ],
    "source_reconciliation": [
        "source",
        "snapshot_id",
        "parsed_rows",
        "accepted_rows",
        "duplicate_rows",
        "quarantined_rows",
        "out_of_scope_rows",
        "completeness_level",
    ],
    "violation_code_coverage": ["month", "violation_rows", "known_code_rows", "missing_code_rows"],
    "coverage_month": ["source", "event_month", "snapshot_id", "observed_records", "distinct_facilities", "status"],
    "facility_month_activity": ["facility_id", "month", "recorded_visits", "violation_rows"],
}
VISIT_TYPE_LABELS = {
    "ROUTINE": "Routine inspection (1 - INSPECTION)",
    "FOLLOW_UP": "Re-inspection (2 - RE-INSPECTION)",
    "OTHER": "Any other non-blank TYPE",
    "UNKNOWN": "Blank TYPE",
}


@dataclass
class SourceInput:
    """One accepted member of the snapshot set a release is built from."""

    source: str
    snapshot_id: str
    received_at_utc: str
    completeness_level: str
    key_mode: str
    rows: list[dict]
    dispositions: Dispositions


def coverage_months(rows: list[dict], received_at_utc: str) -> dict[str, str]:
    """PARTIAL for the feed's first month and the local month of receipt, GAP for empty months between, else OBSERVED."""
    months = {row["event_date"][:7] for row in rows}
    if not months:
        return {}
    received = local_month(parse_utc(received_at_utc))
    first, last = min(months), max(months)
    statuses, cursor = {}, first
    while cursor <= last:
        if cursor not in months:
            statuses[cursor] = "GAP"
        elif cursor in (first, received):
            statuses[cursor] = "PARTIAL"
        else:
            statuses[cursor] = "OBSERVED"
        cursor = next_month(cursor)
    return statuses


def compute_reports(inputs: dict[str, SourceInput]) -> dict[str, list[dict]]:
    inspections = inputs["inspections"].dispositions.accepted
    violations = inputs["violations"].dispositions.accepted
    coverage = {
        source: coverage_months(inputs[source].dispositions.accepted, inputs[source].received_at_utc)
        for source in ("inspections", "violations")
    }

    by_month: dict[str, list[dict]] = {}
    for row in inspections:
        by_month.setdefault(row["event_date"][:7], []).append(row)
    monthly = []
    for month in sorted(by_month):
        in_month = by_month[month]
        for kind in ["ALL"] + sorted({row["visit_type"] for row in in_month}):
            selected = [row for row in in_month if kind == "ALL" or row["visit_type"] == kind]
            scored = [row for row in selected if row["score_status"] == "SCORED"]
            total = sum((row["score"] for row in scored), Decimal(0))
            monthly.append(
                {
                    "month": month,
                    "visit_type": kind,
                    "recorded_visits": len(selected),
                    "scored_visits": len(scored),
                    "unscored_visits": len(selected) - len(scored),
                    "score_sum": quantize(total, "0.01"),
                    "mean_score": quantize(total / len(scored), "0.0001") if scored else None,
                    "distinct_facilities": len({row["facility_id"] for row in selected}),
                    "coverage_status": coverage["inspections"].get(month),
                }
            )

    reconciliation = [
        {
            "source": source,
            "snapshot_id": inputs[source].snapshot_id,
            **inputs[source].dispositions.counts,
            "completeness_level": inputs[source].completeness_level,
        }
        for source in SOURCES
    ]

    violation_months: dict[str, list[dict]] = {}
    for row in violations:
        violation_months.setdefault(row["event_date"][:7], []).append(row)
    code_coverage = []
    for month in sorted(violation_months):
        rows = violation_months[month]
        known = sum(row["code_status"] == "KNOWN" for row in rows)
        code_coverage.append(
            {
                "month": month,
                "violation_rows": len(rows),
                "known_code_rows": known,
                "missing_code_rows": len(rows) - known,
            }
        )

    coverage_rows = []
    for source in ("inspections", "violations"):
        grouped: dict[str, list[dict]] = {}
        for row in inputs[source].dispositions.accepted:
            grouped.setdefault(row["event_date"][:7], []).append(row)
        for month, status in sorted(coverage[source].items()):
            rows = grouped.get(month, [])
            coverage_rows.append(
                {
                    "source": source,
                    "event_month": month,
                    "snapshot_id": inputs[source].snapshot_id,
                    "observed_records": len(rows),
                    "distinct_facilities": len({row["facility_id"] for row in rows}),
                    "status": status,
                }
            )

    # each fact is aggregated to facility-month on its own first, then the two are joined (no fan-out)
    activity: dict[tuple[str, str], list[int]] = {}
    for row in inspections:
        activity.setdefault((row["facility_id"], row["event_date"][:7]), [0, 0])[0] += 1
    for row in violations:
        activity.setdefault((row["facility_id"], row["event_date"][:7]), [0, 0])[1] += 1
    facility_months = [
        {"facility_id": facility, "month": month, "recorded_visits": visits, "violation_rows": count}
        for (facility, month), (visits, count) in sorted(activity.items())
    ]

    return {
        "inspection_monthly": monthly,
        "source_reconciliation": reconciliation,
        "violation_code_coverage": code_coverage,
        "coverage_month": coverage_rows,
        "facility_month_activity": facility_months,
    }


def write_reports(folder: Path, reports: dict[str, list[dict]]) -> None:
    for name, header in REPORT_HEADERS.items():
        write_csv(folder / f"{name}.csv", header, reports[name])


def write_tables(folder: Path, inputs: dict[str, SourceInput], ambiguous_keys: set[str]) -> None:
    """The release's Parquet tables, built from the latest accepted snapshot of each source."""
    ins, vio, inv = inputs["inspections"], inputs["violations"], inputs["inventory"]

    def inspection_rows():
        for row in ins.dispositions.accepted:
            key = event_key("inspections", ins.key_mode, row, ins.snapshot_id)
            yield {
                "inspection_id": key,
                "visit_key": key,
                "facility_id": row["facility_id"],
                "inspection_date": row["event_date"],
                "visit_type_raw": row["visit_type_raw"],
                "visit_type": row["visit_type"],
                "score": quantize(row["score"], "0.01") if row["score_status"] == "SCORED" else None,
                "score_status": row["score_status"],
                "identity_status": "AMBIGUOUS" if key in ambiguous_keys else identity_status(ins.key_mode),
                "snapshot_id": ins.snapshot_id,
                "source_row_ordinal": row["ordinal"],
            }

    write_parquet(
        folder / "fact_inspection.parquet",
        {
            "inspection_id": "VARCHAR",
            "visit_key": "VARCHAR",
            "facility_id": "VARCHAR",
            "inspection_date": "DATE",
            "visit_type_raw": "VARCHAR",
            "visit_type": "VARCHAR",
            "score": "DECIMAL(5,2)",
            "score_status": "VARCHAR",
            "identity_status": "VARCHAR",
            "snapshot_id": "VARCHAR",
            "source_row_ordinal": "INTEGER",
        },
        inspection_rows(),
    )

    def violation_rows():
        for row in vio.dispositions.accepted:
            yield {
                "violation_id": event_key("violations", vio.key_mode, row, vio.snapshot_id),
                "facility_id": row["facility_id"],
                "violation_date": row["event_date"],
                "violation_code": row["violation_code"],
                "code_status": row["code_status"],
                "severity": row["severity"],
                "observation_type": row["observation_type"],
                "cdc_risk_factor": row["cdc_risk_factor"],
                "form_item": row["form_item"],
                "item_text": row["item_text"],
                "outcome_code": row["outcome_code"],
                "points": row["points"],
                "snapshot_id": vio.snapshot_id,
                "source_row_ordinal": row["ordinal"],
            }

    write_parquet(
        folder / "fact_violation.parquet",
        {
            "violation_id": "VARCHAR",
            "facility_id": "VARCHAR",
            "violation_date": "DATE",
            "violation_code": "VARCHAR",
            "code_status": "VARCHAR",
            "severity": "VARCHAR",
            "observation_type": "VARCHAR",
            "cdc_risk_factor": "VARCHAR",
            "form_item": "INTEGER",
            "item_text": "VARCHAR",
            "outcome_code": "VARCHAR",
            "points": "DECIMAL(6,2)",
            "snapshot_id": "VARCHAR",
            "source_row_ordinal": "INTEGER",
        },
        violation_rows(),
    )

    in_inventory = {row["facility_id"] for row in inv.dispositions.accepted}
    facilities = sorted({row["facility_id"] for source in SOURCES for row in inputs[source].dispositions.accepted})
    write_parquet(
        folder / "dim_facility.parquet",
        {"facility_id": "VARCHAR", "identity_status": "VARCHAR", "in_latest_inventory": "BOOLEAN"},
        (
            {"facility_id": f, "identity_status": "VERIFIED_KEY", "in_latest_inventory": f in in_inventory}
            for f in facilities
        ),
    )

    write_parquet(
        folder / "facility_inventory.parquet",
        {
            "facility_id": "VARCHAR",
            "snapshot_id": "VARCHAR",
            "facility_type": "VARCHAR",
            "city": "VARCHAR",
            "postal_code": "VARCHAR",
            "inventory_as_of_utc": "TIMESTAMPTZ",
        },
        (
            {
                "facility_id": row["facility_id"],
                "snapshot_id": inv.snapshot_id,
                "facility_type": row["facility_type"],
                "city": row["city"],
                "postal_code": row["postal_code"],
                "inventory_as_of_utc": inv.received_at_utc,
            }
            for row in inv.dispositions.accepted
        ),
    )

    dates = [
        row["event_date"] for source in ("inspections", "violations") for row in inputs[source].dispositions.accepted
    ]
    calendar = []
    if dates:
        day, last = date.fromisoformat(min(dates)), date.fromisoformat(max(dates))
        while day <= last:
            calendar.append(
                {
                    "date": day.isoformat(),
                    "year": day.year,
                    "month": day.strftime("%Y-%m"),
                    "quarter": (day.month - 1) // 3 + 1,
                    "iso_weekday": day.isoweekday(),
                }
            )
            day += timedelta(days=1)
    write_parquet(
        folder / "dim_date.parquet",
        {"date": "DATE", "year": "INTEGER", "month": "VARCHAR", "quarter": "INTEGER", "iso_weekday": "INTEGER"},
        calendar,
    )

    raw_types: dict[str, set[str]] = {}
    for row in ins.dispositions.accepted:
        raw_types.setdefault(row["visit_type"], set()).add(row["visit_type_raw"])
    write_parquet(
        folder / "dim_visit_type.parquet",
        {"visit_type": "VARCHAR", "label": "VARCHAR", "raw_values": "VARCHAR"},
        (
            {"visit_type": kind, "label": label, "raw_values": "; ".join(sorted(raw_types.get(kind, set())))}
            for kind, label in VISIT_TYPE_LABELS.items()
        ),
    )

    codes: dict[str, int] = {}
    for row in vio.dispositions.accepted:
        codes[row["violation_code"] or "UNKNOWN"] = codes.get(row["violation_code"] or "UNKNOWN", 0) + 1
    write_parquet(
        folder / "dim_violation_code.parquet",
        {"violation_code": "VARCHAR", "code_status": "VARCHAR", "violation_rows": "BIGINT"},
        (
            {
                "violation_code": code,
                "code_status": "MISSING_CODE" if code == "UNKNOWN" else "KNOWN",
                "violation_rows": count,
            }
            for code, count in sorted(codes.items())
        ),
    )

    def disposition_rows():
        for source in SOURCES:
            for record in inputs[source].dispositions.records:
                yield {
                    "snapshot_id": inputs[source].snapshot_id,
                    "source_row_ordinal": record["ordinal"],
                    "source": source,
                    "disposition": record["disposition"],
                    "reason_code": record["reason_code"],
                    "record_key": record["record_key"],
                }

    write_parquet(
        folder / "row_disposition.parquet",
        {
            "snapshot_id": "VARCHAR",
            "source_row_ordinal": "INTEGER",
            "source": "VARCHAR",
            "disposition": "VARCHAR",
            "reason_code": "VARCHAR",
            "record_key": "VARCHAR",
        },
        disposition_rows(),
    )
