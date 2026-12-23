"""Reference cases, fixture export and acceptance checks for the implementation playbook.

Run from the repository root:

  python3 docs/implementation/check_examples.py                  recompute every reference group
  python3 docs/implementation/check_examples.py --export DIR     write fixture inputs and expected results
  python3 docs/implementation/check_examples.py --compare FILE   check golden groups computed by your functions
  python3 docs/implementation/check_examples.py --accept STEP --cli "CMD"
                                                                 run one step's commands and check the artifacts

The first three modes use only the standard library (Python 3.11 or newer). --accept reads Parquet
through duckdb, so run it inside the project environment. Names and formats follow
docs/implementation/CONTRACTS.md, and every expected value is recomputed here on each run.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

CASE_FILE = Path(__file__).with_name("REFERENCE_CASES.json")
NY = ZoneInfo("America/New_York")
SOURCES = ("inspections", "violations", "inventory")
BOM_SOURCES = {"violations"}
TOLERANCE = 1e-6
POLICY_VERSIONS = {"contract": "sources-1", "history": "history-1", "quality": "quality-1", "transform": "transform-1"}
KEY_MODES = {"inspections": "object_id", "violations": "object_id", "inventory": "facility_id"}
REQUIRED_COLUMNS = {
    "inspections": {"objectid", "hsisid", "date", "score", "type"},
    "violations": {"objectid", "hsisid", "inspectdate", "violationcode"},
    "inventory": {"objectid", "hsisid", "facilitytype"},
}
VISIT_TYPES = {"1 - INSPECTION": "ROUTINE", "2 - RE-INSPECTION": "FOLLOW_UP"}
GOLDEN_GROUPS = ("point_in_time", "labels", "evaluation", "disclosure")
STEPS = ("step1", "step2", "step3", "step4", "step9", "step10")
HISTORY_COLUMNS = (
    "visit_key",
    "version_seq",
    "history_position",
    "snapshot_id",
    "change_kind",
    "state",
    "facility_id",
    "event_date",
    "visit_type",
    "score",
    "score_status",
)
REPORT_KEYS = {
    "inspection_monthly": ("month", "visit_type"),
    "source_reconciliation": ("source",),
    "violation_code_coverage": ("month",),
    "coverage_month": ("source", "event_month"),
    "facility_month_activity": ("facility_id", "month"),
}


# --------------------------------------------------------------------------- small helpers


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, day_time(0), NY).astimezone(UTC)


def snapshot_uuid(group: int, index: int) -> str:
    """Deterministic fixture snapshot ID: group in the fourth field, 1-based member index in the fifth."""
    return f"00000000-0000-0000-{group:04x}-{index + 1:012x}"


def canon_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def is_number(text) -> bool:
    if isinstance(text, bool):
        return False
    if isinstance(text, (int, float)):
        return True
    try:
        Decimal(str(text))
        return str(text).strip() != ""
    except InvalidOperation:
        return False


def differences(expected, observed, path="$") -> list[str]:
    """Exact for text, booleans, nulls and integer pairs; numbers otherwise within TOLERANCE."""
    if isinstance(expected, dict):
        if not isinstance(observed, dict):
            return [f"{path}: expected an object, found {type(observed).__name__}"]
        problems = []
        for key in sorted(set(expected) | set(observed), key=str):
            if key not in observed:
                problems.append(f"{path}.{key}: missing")
            elif key not in expected:
                problems.append(f"{path}.{key}: not expected")
            else:
                problems += differences(expected[key], observed[key], f"{path}.{key}")
        return problems
    if isinstance(expected, list):
        if not isinstance(observed, list):
            return [f"{path}: expected a list, found {type(observed).__name__}"]
        if len(expected) != len(observed):
            return [f"{path}: expected {len(expected)} items, found {len(observed)}"]
        problems = []
        for index, (left, right) in enumerate(zip(expected, observed)):
            problems += differences(left, right, f"{path}[{index}]")
        return problems
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if isinstance(observed, bool) or not isinstance(observed, (int, float)):
            return [f"{path}: expected {expected!r}, found {observed!r}"]
        if isinstance(expected, int) and isinstance(observed, int):
            return [] if expected == observed else [f"{path}: expected {expected}, found {observed}"]
        return [] if abs(expected - observed) <= TOLERANCE else [f"{path}: expected {expected}, found {observed}"]
    return (
        []
        if expected == observed and type(expected) is type(observed)
        else [f"{path}: expected {expected!r}, found {observed!r}"]
    )


def cells_equal(expected: str, observed: str) -> bool:
    if is_number(expected) and is_number(observed):
        return abs(Decimal(str(expected)) - Decimal(str(observed))) <= Decimal(str(TOLERANCE))
    return str(expected) == str(observed)


# --------------------------------------------------------------------------- synthetic payloads


def render_csv(header, rows, bom=False) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return (("\ufeff" if bom else "") + buffer.getvalue()).encode("utf-8")


def demo_tables(demo):
    scores = [score for score, count in demo["score_groups"] for _ in range(count)]
    codes = [code for code, count in demo["violation_groups"] for _ in range(count)]
    day, kind = demo["event_date_text"], demo["visit_type_text"]
    return {
        "inspections": (
            ["OBJECTID", "HSISID", "DATE_", "TYPE", "SCORE"],
            [[str(i), f"{i:06d}", day, kind, score or ""] for i, score in enumerate(scores, 1)],
        ),
        "violations": (
            ["OBJECTID", "HSISID", "INSPECTDATE", "VIOLATIONCODE", "COMMENTS"],
            [[str(i), f"{i:06d}", day, code or "", demo["violation_comment"]] for i, code in enumerate(codes, 1)],
        ),
        "inventory": (
            ["OBJECTID", "HSISID", "NAME", "FACILITYTYPE"],
            [[str(i), f"{i:06d}", f"Synthetic facility {i}", demo["facility_type"]] for i in range(1, len(scores) + 1)],
        ),
    }


def facility_date_tables(spec, demo):
    facility, day, kind = spec["facility_id"], demo["event_date_text"], demo["visit_type_text"]
    return {
        "inspections": (
            ["OBJECTID", "HSISID", "DATE_", "TYPE", "SCORE"],
            [[str(i), facility, day, kind, score] for i, score in enumerate(spec["inspection_scores"], 1)],
        ),
        "violations": (
            ["OBJECTID", "HSISID", "INSPECTDATE", "VIOLATIONCODE", "COMMENTS"],
            [[str(i), facility, day, code, "Synthetic note"] for i, code in enumerate(spec["violation_codes"], 1)],
        ),
        "inventory": (
            ["OBJECTID", "HSISID", "NAME", "FACILITYTYPE"],
            [["1", facility, "Synthetic facility 777", demo["facility_type"]]],
        ),
    }


def render_tables(tables) -> dict[str, bytes]:
    return {source: render_csv(*tables[source], bom=source in BOM_SOURCES) for source in SOURCES}


def member(source, snapshot_id, payload, received, count, method="declared_count"):
    if method == "none":
        corroboration = {"method": "none", "count_before": None, "count_after": None}
    else:
        corroboration = {"method": method, "count_before": count, "count_after": count}
    return {
        "source": source,
        "snapshot_id": snapshot_id,
        "file": f"{source}.csv",
        "bytes": len(payload),
        "payload_sha256": sha256(payload),
        "received_at_utc": received,
        "corroboration": corroboration,
    }


def manifest_document(snapshot_sets):
    return {
        "schema_version": 2,
        "data_class": "synthetic",
        "policy_versions": POLICY_VERSIONS,
        "key_modes": KEY_MODES,
        "snapshot_sets": snapshot_sets,
    }


def bundle(pull_id, payloads, counts, received, group=None, ids=None, methods=None, overrides=None):
    """Return (manifest, {file name: bytes}) for one snapshot set."""
    members = []
    for index, source in enumerate(SOURCES):
        snapshot_id = ids[source] if ids else snapshot_uuid(group, index)
        item = member(
            source,
            snapshot_id,
            payloads[source],
            received,
            counts[source],
            (methods or {}).get(source, "declared_count"),
        )
        for key, value in (overrides or {}).get(source, {}).items():
            if key in ("count_before", "count_after"):
                item["corroboration"][key] = value
            else:
                item[key] = value
        members.append(item)
    return (
        manifest_document([{"pull_id": pull_id, "members": members}]),
        {f"{source}.csv": payloads[source] for source in SOURCES},
    )


def demo_bundle(cases):
    demo = cases["demo"]
    tables = demo_tables(demo)
    counts = {source: len(tables[source][1]) for source in SOURCES}
    return bundle(demo["pull_id"], render_tables(tables), counts, demo["received_at_utc"], ids=demo["snapshot_ids"])


def facility_date_bundle(cases):
    spec = cases["facility_date"]
    tables = facility_date_tables(spec, cases["demo"])
    counts = {source: len(tables[source][1]) for source in SOURCES}
    return bundle(spec["pull_id"], render_tables(tables), counts, spec["received_at_utc"], group=0x0001)


def unchanged_bundle(cases):
    demo = cases["demo"]
    tables = demo_tables(demo)
    counts = {source: len(tables[source][1]) for source in SOURCES}
    return bundle("unchanged-2024-02-12", render_tables(tables), counts, "2024-02-12T12:00:00Z", group=0x0200)


def scenario_bundle(cases, name, spec, index):
    demo = cases["demo"]
    tables = demo_tables(demo)
    payloads = render_tables(tables)
    counts = {source: len(tables[source][1]) for source in SOURCES}
    methods, overrides = {}, {}
    source, mutation = spec["source"], spec["mutation"]
    bom = source in BOM_SOURCES
    if mutation == "drop_last_record":
        header, rows = tables[source]
        payloads[source] = render_csv(header, rows[:-1], bom=bom)
    elif mutation == "cut_last_two_bytes":
        payloads[source] = payloads[source][:-2]
    elif mutation == "cut_after_first_line_of_last_comment":
        data = payloads[source]
        payloads[source] = data[: data.rindex(b"note\n") + len(b"note\n")]
    elif mutation == "count_after_plus_one":
        overrides[source] = {"count_after": counts[source] + 1}
    elif mutation == "rename_hsisid_column":
        header, rows = tables[source]
        payloads[source] = render_csv(
            ["FACILITY_ID" if column == "HSISID" else column for column in header], rows, bom=bom
        )
    elif mutation == "duplicate_score_column":
        header, rows = tables[source]
        payloads[source] = render_csv(header + ["Score"], [row + [row[4]] for row in rows], bom=bom)
    elif mutation == "extra_field_in_first_record":
        header, rows = tables[source]
        payloads[source] = render_csv(header, [rows[0] + ["EXTRA"]] + rows[1:], bom=bom)
    elif mutation == "wrong_manifest_hash":
        overrides[source] = {"payload_sha256": sha256(b"not the payload")}
    elif mutation == "invalid_byte_in_first_name":
        payloads[source] = payloads[source].replace(b"Synthetic facility 1,", b"\xffynthetic facility 1,", 1)
    elif mutation == "header_only":
        header, _ = tables[source]
        payloads[source] = render_csv(header, [], bom=bom)
        counts[source] = 0
    elif mutation == "no_corroboration":
        methods[source] = "none"
    elif mutation is not None:
        raise ValueError(f"Unknown mutation {mutation}")
    return bundle(
        f"scenario-{name}",
        payloads,
        counts,
        demo["received_at_utc"],
        group=0x0100 + index,
        methods=methods,
        overrides=overrides,
    )


def apply_changes(header, rows, changes):
    rows = [list(row) for row in rows]
    by_id = {int(row[0]): row for row in rows}
    removed = set()
    for change in changes:
        if change.get("remove"):
            removed.add(change["objectid"])
            continue
        for column, value in change["set"].items():
            by_id[change["objectid"]][header.index(column)] = value
    return header, [row for row in rows if int(row[0]) not in removed]


def history_bundles(cases):
    demo = cases["demo"]
    result = []
    for position, capture in enumerate(cases["history_sequence"]["captures"], 1):
        tables = demo_tables(demo)
        tables["inspections"] = apply_changes(*tables["inspections"], capture["changes"])
        counts = {source: len(tables[source][1]) for source in SOURCES}
        methods = {"inspections": capture.get("corroboration", "declared_count")}
        result.append(
            (
                capture["label"],
                bundle(
                    f"history-{capture['label']}",
                    render_tables(tables),
                    counts,
                    capture["received_at_utc"],
                    group=0x0300 + position,
                    methods=methods,
                ),
            )
        )
    return result


def snapshot_set_id(manifest) -> str:
    members = sorted(manifest["snapshot_sets"][0]["members"], key=lambda item: item["source"])
    return sha256(canonical([[item["source"], item["snapshot_id"], item["payload_sha256"]] for item in members]))


def content_set_digest(manifest) -> str:
    members = sorted(manifest["snapshot_sets"][0]["members"], key=lambda item: item["source"])
    return sha256(canonical([[item["source"], item["payload_sha256"]] for item in members]))


# --------------------------------------------------------------------------- source acceptance (CONTRACTS §5)


def check_member(payload: bytes | None, item) -> dict:
    def reject(reason):
        return {"status": "REJECTED", "reason_code": reason, "parsed_rows": None, "completeness_level": None}

    if payload is None:
        return reject("MANIFEST_PAYLOAD_MISSING")
    if sha256(payload) != item["payload_sha256"] or len(payload) != item["bytes"]:
        return reject("MANIFEST_HASH_MISMATCH")
    if len(payload) > 512 * 1024 * 1024:
        return reject("SOURCE_BYTE_LIMIT")
    body = payload[3:] if payload.startswith(b"\xef\xbb\xbf") else payload
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return reject("CSV_ENCODING")
    if text and not text.endswith("\n"):
        return reject("CSV_MISSING_TERMINATOR")
    try:
        records = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        return reject("CSV_PARSE")
    if not records:
        return reject("CSV_HEADER_MISSING_REQUIRED")
    header, rows = records[0], records[1:]
    names = [canon_name(column) for column in header]
    if len(set(names)) != len(names):
        return reject("CSV_HEADER_DUPLICATE")
    if not REQUIRED_COLUMNS[item["source"]] <= set(names):
        return reject("CSV_HEADER_MISSING_REQUIRED")
    if any(len(row) != len(header) for row in rows):
        return reject("CSV_ROW_WIDTH")
    if not rows:
        return reject("CSV_EMPTY")
    corroboration = item["corroboration"]
    if corroboration["method"] != "none":
        if corroboration["count_before"] != corroboration["count_after"]:
            return reject("COMPLETENESS_SOURCE_CHANGED_DURING_PULL")
        if len(rows) != corroboration["count_before"]:
            return reject("COMPLETENESS_COUNT_MISMATCH")
        level = "CORROBORATED"
    else:
        level = "STRUCTURAL_ONLY"
    return {"status": "ACCEPTED", "reason_code": None, "parsed_rows": len(rows), "completeness_level": level}


def run_outcome(manifest, payloads) -> dict:
    members = manifest["snapshot_sets"][0]["members"]
    sources = {item["source"]: check_member(payloads.get(item["file"]), item) for item in members}
    rejected = [result for result in sources.values() if result["status"] == "REJECTED"]
    warnings = sorted(
        {"STRUCTURAL_ONLY_INPUT"}
        if any(r["completeness_level"] == "STRUCTURAL_ONLY" for r in sources.values())
        else set()
    )
    return {
        "run_status": "REJECTED" if rejected else "COMPLETED",
        "exit_code": 3 if rejected else 0,
        "reason_code": rejected[0]["reason_code"] if rejected else None,
        "warnings": warnings,
        "sources": {
            name: {
                "status": result["status"],
                "reason_code": result["reason_code"],
                "completeness_level": result["completeness_level"],
            }
            for name, result in sources.items()
        },
    }


# --------------------------------------------------------------------------- rows, reports and history (§5, §7, §9)


def civil_date(text: str):
    value = text.strip()
    for pattern in (r"(\d{4})-(\d{2})-(\d{2})", r"(\d{4})/(\d{2})/(\d{2})", r"(\d{4})/(\d{2})/(\d{2}) 00:00:00\+00"):
        match = re.fullmatch(pattern, value)
        if match:
            try:
                return date(*map(int, match.groups())).isoformat()
            except ValueError:
                return None
    return None


def parse_score(text: str):
    value = text.strip()
    if not value:
        return None, "BLANK"
    if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", value) or not Decimal(0) <= Decimal(value) <= Decimal(100):
        return None, "INVALID"
    return Decimal(value), "SCORED"


def canonical_visit_type(raw: str) -> str:
    raw = raw.strip()
    return VISIT_TYPES.get(raw, "OTHER" if raw else "UNKNOWN")


def csv_records(payload: bytes) -> list[dict]:
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
    return [{canon_name(key): value for key, value in row.items()} for row in reader]


def parse_record(source, record, ordinal) -> tuple[str | None, dict]:
    parsed = {
        "ordinal": ordinal,
        "facility_id": record.get("hsisid", "").strip(),
        "record_id": record.get("objectid", "").strip(),
    }
    reason = None
    if not parsed["facility_id"]:
        reason = "MISSING_FACILITY_ID"
    elif not parsed["record_id"]:
        reason = "MISSING_RECORD_ID"
    if source == "inspections":
        parsed["event_date"] = civil_date(record.get("date", ""))
        parsed["score"], parsed["score_status"] = parse_score(record.get("score", ""))
        parsed["score_text"] = record.get("score", "").strip()
        parsed["visit_type_raw"] = record.get("type", "").strip()
        parsed["visit_type"] = canonical_visit_type(record.get("type", ""))
    elif source == "violations":
        parsed["event_date"] = civil_date(record.get("inspectdate", ""))
        code = record.get("violationcode", "").strip()
        parsed["violation_code"], parsed["code_status"] = (code, "KNOWN") if code else (None, "MISSING_CODE")
    else:
        parsed["facility_type"] = record.get("facilitytype", "").strip() or None
    if reason is None and source != "inventory" and parsed["event_date"] is None:
        reason = "INVALID_EVENT_DATE"
    if reason is None and source == "inspections" and parsed["score_status"] == "INVALID":
        reason = "INVALID_SCORE"
    return reason, parsed


def dispositions(source, payload) -> tuple[list[dict], dict]:
    records = csv_records(payload)
    counts = {
        "parsed_rows": len(records),
        "accepted_rows": 0,
        "duplicate_rows": 0,
        "quarantined_rows": 0,
        "out_of_scope_rows": 0,
    }
    groups: dict[str, list] = {}
    for ordinal, record in enumerate(records, 1):
        reason, parsed = parse_record(source, record, ordinal)
        if reason:
            counts["quarantined_rows"] += 1
            continue
        key = parsed["facility_id"] if source == "inventory" else parsed["record_id"]
        groups.setdefault(key, []).append((parsed, json.dumps(record, sort_keys=True)))
    accepted = []
    for members in groups.values():
        if len({raw for _, raw in members}) > 1:
            counts["quarantined_rows"] += len(members)
        else:
            accepted.append(members[0][0])
            counts["accepted_rows"] += 1
            counts["duplicate_rows"] += len(members) - 1
    return accepted, counts


def next_month(month: str) -> str:
    year, number = map(int, month.split("-"))
    return f"{year + number // 12}-{number % 12 + 1:02d}"


def coverage_months(rows, received_at_utc) -> dict[str, str]:
    months = {row["event_date"][:7] for row in rows}
    if not months:
        return {}
    received_month = utc(received_at_utc).astimezone(NY).strftime("%Y-%m")
    first, last = min(months), max(months)
    statuses, cursor = {}, first
    while cursor <= last:
        if cursor not in months:
            statuses[cursor] = "GAP"
        elif cursor in (first, received_month):
            statuses[cursor] = "PARTIAL"
        else:
            statuses[cursor] = "OBSERVED"
        cursor = next_month(cursor)
    return statuses


def money(value: Decimal, places: str) -> str:
    return str(value.quantize(Decimal(places), rounding=ROUND_HALF_EVEN))


def reference_reports(manifest, payloads) -> dict:
    members = {item["source"]: item for item in manifest["snapshot_sets"][0]["members"]}
    accepted, counts = {}, {}
    for source in SOURCES:
        accepted[source], counts[source] = dispositions(source, payloads[members[source]["file"]])
    inspections, violations = accepted["inspections"], accepted["violations"]
    coverage = {
        source: coverage_months(accepted[source], members[source]["received_at_utc"])
        for source in ("inspections", "violations")
    }
    monthly = []
    for month in sorted({row["event_date"][:7] for row in inspections}):
        in_month = [row for row in inspections if row["event_date"][:7] == month]
        for kind in ["ALL"] + sorted({row["visit_type"] for row in in_month}):
            selected = [row for row in in_month if kind == "ALL" or row["visit_type"] == kind]
            scored = [row for row in selected if row["score_status"] == "SCORED"]
            total = sum((row["score"] for row in scored), Decimal(0))
            monthly.append(
                {
                    "month": month,
                    "visit_type": kind,
                    "recorded_visits": str(len(selected)),
                    "scored_visits": str(len(scored)),
                    "unscored_visits": str(len(selected) - len(scored)),
                    "score_sum": money(total, "0.01"),
                    "mean_score": money(total / len(scored), "0.0001") if scored else "",
                    "distinct_facilities": str(len({row["facility_id"] for row in selected})),
                    "coverage_status": coverage["inspections"].get(month, ""),
                }
            )
    reconciliation = [
        {
            "source": source,
            "snapshot_id": members[source]["snapshot_id"],
            **{key: str(value) for key, value in counts[source].items()},
            "completeness_level": "STRUCTURAL_ONLY"
            if members[source]["corroboration"]["method"] == "none"
            else "CORROBORATED",
        }
        for source in SOURCES
    ]
    code_coverage = []
    for month in sorted({row["event_date"][:7] for row in violations}):
        rows = [row for row in violations if row["event_date"][:7] == month]
        known = sum(row["code_status"] == "KNOWN" for row in rows)
        code_coverage.append(
            {
                "month": month,
                "violation_rows": str(len(rows)),
                "known_code_rows": str(known),
                "missing_code_rows": str(len(rows) - known),
            }
        )
    coverage_rows = []
    for source in ("inspections", "violations"):
        for month, status in sorted(coverage[source].items()):
            rows = [row for row in accepted[source] if row["event_date"][:7] == month]
            coverage_rows.append(
                {
                    "source": source,
                    "event_month": month,
                    "snapshot_id": members[source]["snapshot_id"],
                    "observed_records": str(len(rows)),
                    "distinct_facilities": str(len({row["facility_id"] for row in rows})),
                    "status": status,
                }
            )
    activity: dict[tuple, list[int]] = {}
    for row in inspections:
        activity.setdefault((row["facility_id"], row["event_date"][:7]), [0, 0])[0] += 1
    for row in violations:
        activity.setdefault((row["facility_id"], row["event_date"][:7]), [0, 0])[1] += 1
    facility_months = [
        {"facility_id": facility, "month": month, "recorded_visits": str(visits), "violation_rows": str(rows)}
        for (facility, month), (visits, rows) in sorted(activity.items())
    ]
    facilities = sorted({row["facility_id"] for source in SOURCES for row in accepted[source]})
    return {
        "inspection_monthly": monthly,
        "source_reconciliation": reconciliation,
        "violation_code_coverage": code_coverage,
        "coverage_month": coverage_rows,
        "facility_month_activity": facility_months,
        "dim_facility_ids": facilities,
    }


def fingerprint(row) -> str:
    return sha256(canonical([row["facility_id"], row["event_date"], row["visit_type_raw"], row["score_text"]]))


def derive_history(bundles) -> list[dict]:
    """Reference derivation of silver.visit_version (CONTRACTS §7) for object_id mode."""
    latest: dict[str, dict] = {}
    frozen: set[str] = set()
    sequence: dict[str, int] = {}
    output = []
    for position, (_, (manifest, payloads)) in enumerate(bundles, 1):
        item = next(m for m in manifest["snapshot_sets"][0]["members"] if m["source"] == "inspections")
        corroborated = item["corroboration"]["method"] != "none"
        current = {}
        for ordinal, record in enumerate(csv_records(payloads[item["file"]]), 1):
            reason, parsed = parse_record("inspections", record, ordinal)
            if reason in (None, "INVALID_SCORE"):
                current[f"inspections:oid:{parsed['record_id']}"] = parsed
        for key in sorted(set(current) | set(latest), key=lambda text: int(text.rsplit(":", 1)[1])):
            if key in frozen:
                continue
            new, old = current.get(key), latest.get(key)
            if new is not None and old is None:
                kind, state, values = "ADDED", "PRESENT", new
            elif new is not None and new["facility_id"] != old["facility_id"]:
                kind, state, values = "KEY_REASSIGNED", "AMBIGUOUS", new
                frozen.add(key)
            elif new is not None and old["state"] == "ABSENT":
                kind, state, values = "RETURNED", "PRESENT", new
            elif new is not None and fingerprint(new) != fingerprint(old):
                kind, state, values = "CORRECTED", "PRESENT", new
            elif new is None and old is not None and old["state"] == "PRESENT" and corroborated:
                kind, state, values = "ABSENT", "ABSENT", old
            else:
                continue
            sequence[key] = sequence.get(key, 0) + 1
            latest[key] = {**values, "state": state}
            output.append(
                {
                    "visit_key": key,
                    "version_seq": sequence[key],
                    "history_position": position,
                    "snapshot_id": item["snapshot_id"],
                    "change_kind": kind,
                    "state": state,
                    "facility_id": values["facility_id"],
                    "event_date": values["event_date"],
                    "visit_type": values["visit_type"],
                    "score": money(values["score"], "0.01") if values["score_status"] == "SCORED" else None,
                    "score_status": values["score_status"],
                }
            )
    return output


def step4_expectations(cases, bundles) -> list[dict]:
    """Expected receipts for the Step 4 run sequence (CONTRACTS §6 and §8)."""
    by_label = dict(bundles)
    history = derive_history(bundles)
    positions_with_rows = {row["history_position"] for row in history}
    applied: dict[str, int] = {}
    position = 0
    current = None  # (release label, content digest, history position max)
    pending: list[dict] = []
    expectations = []
    for step in cases["step4_sequence"]:
        label = step["capture"]
        manifest = by_label[label][0]
        if step.get("while_previous_holds_lock"):
            expectations.append({"run": step["run"], "status": "SKIPPED_BUSY", "exit_code": 75})
            continue
        set_id, content = snapshot_set_id(manifest), content_set_digest(manifest)
        new_observations = 0 if set_id in applied else 3
        if set_id not in applied:
            position += 1
            applied[set_id] = position
        gained_rows = current is None or any(current[2] < p <= position for p in positions_with_rows)
        changed = current is None or content != current[1] or gained_rows
        recovered, pending = pending, []
        failpoint = step.get("failpoint")
        if failpoint in ("after_stage", "after_install", "after_private_pointer"):
            expectations.append({"run": step["run"], "status": "STARTED", "exit_code": 70, "failpoint": failpoint})
            action = {
                "after_stage": "DISCARDED_STAGING",
                "after_install": "QUARANTINED_RELEASE",
                "after_private_pointer": "COMPLETED_READINESS",
            }[failpoint]
            pending = recovered + [{"run": step["run"], "action": action}]
            if failpoint == "after_private_pointer":
                current = (f"R-{label}", content, position)
            continue
        before = current[0] if current else None
        if changed:
            current = (f"R-{label}", content, position)
        expectations.append(
            {
                "run": step["run"],
                "status": "COMPLETED" if changed else "NO_CHANGE",
                "exit_code": 0,
                "failpoint": failpoint,
                "new_observations": new_observations,
                "history_position_max": position,
                "pointer_before": before,
                "pointer_after": current[0],
                "recovered": recovered,
                "clock": step["clock"],
                "warnings": ["STRUCTURAL_ONLY_INPUT"]
                if manifest["snapshot_sets"][0]["members"][0]["corroboration"]["method"] == "none"
                else [],
            }
        )
    return expectations


# --------------------------------------------------------------------------- research references (§10, §11)


def point_in_time_case(spec) -> dict:
    observations = spec["observations"]
    times = sorted({row["observed_at_utc"] for row in observations}, key=utc)
    position_of = {moment: index for index, moment in enumerate(times, 1)}
    releases = [
        {"data_release_id": f"rel-{index:02d}", "history_position_max": index, "ready_at_utc": moment}
        for index, moment in enumerate(times, 1)
    ]
    sequence: dict[str, int] = {}
    versions = []
    for row in sorted(observations, key=lambda item: utc(item["observed_at_utc"])):
        sequence[row["visit_key"]] = sequence.get(row["visit_key"], 0) + 1
        versions.append(
            {
                "visit_key": row["visit_key"],
                "version_seq": sequence[row["visit_key"]],
                "history_position": position_of[row["observed_at_utc"]],
                "state": row["state"],
                "facility_id": row["facility_id"],
                "event_date": row["event_date"],
                "visit_type": row["visit_type"],
                "score": row["score"],
                "score_status": "SCORED" if row["score"] is not None else "BLANK",
            }
        )
    origins = [
        {
            "origin_date": item["origin_date"],
            "origin_utc": item["origin_utc"],
            "scoring_started_at_utc": utc_text(
                utc(item["origin_utc"]) - timedelta(minutes=spec["scoring_lead_minutes"])
            ),
        }
        for item in spec["origins"]
    ]
    return {"case_schema": 1, "origins": origins, "releases": releases, "versions": versions}


def point_in_time_reference(case) -> dict:
    result = {}
    for origin in case["origins"]:
        start = utc(origin["scoring_started_at_utc"])
        ready = [release for release in case["releases"] if utc(release["ready_at_utc"]) < start]
        pinned = max((release["history_position_max"] for release in ready), default=0)
        latest: dict[str, dict] = {}
        for version in sorted(case["versions"], key=lambda item: item["version_seq"]):
            if version["history_position"] <= pinned:
                latest[version["visit_key"]] = version
        result[origin["origin_date"]] = {
            key: version["score"]
            for key, version in sorted(latest.items())
            if version["state"] == "PRESENT" and version["event_date"] < origin["origin_date"]
        }
    return result


def label_cases(spec) -> dict:
    columns = spec["version_columns"]
    weekly = spec["weekly_captures"]
    grid, moment = [], utc(weekly["first_utc"])
    while moment <= utc(weekly["last_utc"]):
        grid.append(moment)
        moment += timedelta(days=weekly["every_days"])
    output = {
        "case_schema": 1,
        "origin_date": spec["origin_date"],
        "origin_utc": spec["origin_utc"],
        "protocol": spec["protocol"],
        "cases": {},
    }
    for name, case in spec["cases"].items():
        facility = f"F-{name}"
        sequence: dict[str, int] = {}
        versions = []
        for raw in sorted(case.get("versions", []), key=lambda row: utc(row[2])):
            row = dict(zip(columns, raw))
            sequence[row["visit_key"]] = sequence.get(row["visit_key"], 0) + 1
            versions.append(
                {
                    "visit_key": row["visit_key"],
                    "version_seq": sequence[row["visit_key"]],
                    "facility_id": row.get("facility_id") or facility,
                    "event_date": row["event_date"],
                    "observed_at_utc": row["observed_at_utc"],
                    "state": row["state"],
                    "visit_type": row["visit_type"],
                    "score": row["score"],
                    "score_status": "SCORED" if row["score"] is not None else "BLANK",
                }
            )
        moments = set(grid) | {utc(version["observed_at_utc"]) for version in versions}
        for start, end in case.get("capture_gaps", []):
            moments = {m for m in moments if not utc(start) <= m < utc(end)}
        evidence = []
        for index, record in enumerate(case.get("evidence", []), 1):
            evidence.append(
                {
                    "record_id": f"{name}-{index}",
                    "assertion": record["assertion"],
                    "visit_key": record.get("visit_key"),
                    "facility_id": facility if record["assertion"] == "CONFIRMED_EXIT" else None,
                    "exit_date": record.get("exit_date"),
                    "recorded_at_utc": record["recorded_at_utc"],
                }
            )
        output["cases"][name] = {
            "facility_id": facility,
            "versions": versions,
            "evidence": evidence,
            "captures_utc": [utc_text(m) for m in sorted(moments)],
        }
    return output


def label_windows(origin_date: str, protocol) -> tuple[date, date, datetime]:
    start = date.fromisoformat(origin_date)
    end = start + timedelta(days=protocol["horizon_days"] - 1)
    cutoff = local_midnight(end + timedelta(days=protocol["grace_days"] + 1))
    return start, end, cutoff


def adjudicate(case, origin_date: str, origin_utc: str, protocol) -> dict:
    """Reference implementation of CONTRACTS §11 rules 1-10 for one facility."""
    start, end, cutoff = label_windows(origin_date, protocol)

    def outcome(status, label=None, target=None):
        return {"status": status, "label": label, "target_visit_key": target}

    captures = sorted(m for m in (utc(text) for text in case["captures_utc"]) if utc(origin_utc) < m < cutoff)
    marks = [utc(origin_utc)] + captures + [cutoff]
    if any(later - earlier > timedelta(days=protocol["material_gap_days"]) for earlier, later in zip(marks, marks[1:])):
        return outcome("COVERAGE_GAP")
    evidence = [record for record in case["evidence"] if utc(record["recorded_at_utc"]) < cutoff]
    visible = [version for version in case["versions"] if utc(version["observed_at_utc"]) < cutoff]
    pool = {version["visit_key"] for version in visible if version["facility_id"] == case["facility_id"]}
    latest = {}
    for version in visible:
        if version["visit_key"] in pool and (
            version["visit_key"] not in latest or version["version_seq"] > latest[version["visit_key"]]["version_seq"]
        ):
            latest[version["visit_key"]] = version
    void = {record["visit_key"] for record in evidence if record["assertion"] == "VOID_EVENT_VERIFIED"}
    candidates = sorted(
        (
            version
            for key, version in latest.items()
            if key not in void
            and version["visit_type"] in protocol["routine_types"]
            and start <= date.fromisoformat(version["event_date"]) <= end
        ),
        key=lambda version: version["event_date"],
    )
    exits = [
        date.fromisoformat(record["exit_date"])
        for record in evidence
        if record["assertion"] == "CONFIRMED_EXIT" and record["facility_id"] == case["facility_id"]
    ]
    first_date = date.fromisoformat(candidates[0]["event_date"]) if candidates else None
    if any(day <= end and (first_date is None or day < first_date) for day in exits):
        return outcome("CONFIRMED_EXIT")
    if not candidates:
        return outcome("NO_OBSERVED_VISIT")
    if len(candidates) > 1 and candidates[1]["event_date"] == candidates[0]["event_date"]:
        return outcome("UNRESOLVED_ORDER")
    target = candidates[0]
    key = target["visit_key"]
    history = sorted((v for v in visible if v["visit_key"] == key), key=lambda v: v["version_seq"])
    if target["state"] == "AMBIGUOUS":
        return outcome("UNRESOLVED_IDENTITY", target=key)
    if target["state"] == "ABSENT":
        if not any(r["assertion"] == "ADMIN_REMOVAL_VERIFIED" and r["visit_key"] == key for r in evidence):
            return outcome("UNRESOLVED_WITHDRAWAL", target=key)
        target = [v for v in history if v["state"] == "PRESENT"][-1]
    withdrawn = [
        utc(r["recorded_at_utc"]) for r in evidence if r["assertion"] == "SCORE_WITHDRAWN" and r["visit_key"] == key
    ]
    if withdrawn:
        replacements = [
            v
            for v in history
            if v["state"] == "PRESENT" and v["score_status"] == "SCORED" and utc(v["observed_at_utc"]) > max(withdrawn)
        ]
        if not replacements:
            return outcome("UNRESOLVED_SCORE", target=key)
        target = replacements[-1]
    if target["score_status"] != "SCORED":
        return outcome("UNRESOLVED_SCORE", target=key)
    return outcome("OBSERVED", int(target["score"] < protocol["threshold_below"]), key)


def labels_reference(cases_document) -> dict:
    start, end, cutoff = label_windows(cases_document["origin_date"], cases_document["protocol"])
    return {
        "horizon_start": start.isoformat(),
        "horizon_end": end.isoformat(),
        "evidence_cutoff_utc": utc_text(cutoff),
        "outcomes": {
            name: adjudicate(
                case, cases_document["origin_date"], cases_document["origin_utc"], cases_document["protocol"]
            )
            for name, case in cases_document["cases"].items()
        },
    }


def evaluation_reference(spec) -> dict:
    result = {}
    for name, raw_rows in spec["cases"].items():
        rows = [dict(zip(spec["columns"], row)) for row in raw_rows]

        def skill(sample):
            candidate = sum((row["p_candidate"] - row["y"]) ** 2 for row in sample) / len(sample)
            baseline = sum((row["p_baseline"] - row["y"]) ** 2 for row in sample) / len(sample)
            return None if baseline == 0 else round(1 - candidate / baseline, 6)

        earliest = {}
        for row in sorted(rows, key=lambda item: item["origin_date"]):
            earliest.setdefault(row["target_visit_key"], row)
        result[name] = {
            "facility_months": len(rows),
            "distinct_visits": len(earliest),
            "distinct_facilities": len({row["facility_id"] for row in rows}),
            "facility_month_skill": skill(rows),
            "unique_visit_skill": skill(list(earliest.values())),
            "calibration_gap": round(
                sum(row["p_candidate"] for row in rows) / len(rows) - sum(row["y"] for row in rows) / len(rows), 6
            ),
        }
    return result


def disclosure_reference(spec) -> dict:
    floor = spec["facility_floor"]
    result = {}
    for name, case in spec["deltas"].items():
        before = dict.fromkeys(range(case["facility_count"]), case["initial_contribution"])
        after = before | {case["changed_facility_index"]: case["new_contribution"]}
        changed = sum(before.get(key) != after.get(key) for key in before.keys() | after.keys())
        result[name] = {
            "before_distinct_facilities": len(before),
            "after_distinct_facilities": len(after),
            "changed_contributors": changed,
            "release_delta_allowed": case["cell_kind"] == "descriptive" or changed >= floor,
        }
    for name, case in spec["hierarchies"].items():
        children = case["children"]
        if case["total_facilities"] < floor:
            result[name] = {"total": "suppressed", "children": dict.fromkeys(children, "suppressed")}
            continue
        status = {
            child: ("no_records" if count == 0 else "suppressed" if count < floor else "released")
            for child, count in children.items()
        }
        primary = [child for child, value in status.items() if value == "suppressed"]
        if len(primary) == 1:
            released = sorted((count, child) for child, count in children.items() if status[child] == "released")
            if released:
                status[released[0][1]] = "suppressed"
        result[name] = {"total": "released", "children": status}
    return result


# --------------------------------------------------------------------------- expected results


def public_rows(reports) -> list[dict]:
    rows = []
    for row in reports["inspection_monthly"]:
        if row["visit_type"] not in ("ALL", "ROUTINE", "FOLLOW_UP"):
            continue
        start = date.fromisoformat(row["month"] + "-01")
        end = date.fromisoformat(next_month(row["month"]) + "-01") - timedelta(days=1)
        status = "partial" if row["coverage_status"] == "PARTIAL" else "released"
        rows += [
            {"metric_id": "recorded_visits", "value": row["recorded_visits"], "numerator": "", "denominator": ""},
            {"metric_id": "scored_visits", "value": row["scored_visits"], "numerator": "", "denominator": ""},
            {
                "metric_id": "mean_score",
                "value": row["mean_score"],
                "numerator": row["score_sum"],
                "denominator": row["scored_visits"],
            },
        ]
        for item in rows[-3:]:
            item.update(
                {
                    "slice_id": f"county.month.{row['visit_type']}",
                    "period_start": start.isoformat(),
                    "period_end": end.isoformat(),
                    "visit_type": row["visit_type"],
                    "value_status": status,
                }
            )
        kinds = {r["visit_type"] for r in reports["inspection_monthly"] if r["month"] == row["month"]}
        if row["visit_type"] == "ALL" and "FOLLOW_UP" not in kinds:
            for metric in ("recorded_visits", "scored_visits", "mean_score"):
                rows.append(
                    {
                        "metric_id": metric,
                        "slice_id": "county.month.FOLLOW_UP",
                        "period_start": start.isoformat(),
                        "period_end": end.isoformat(),
                        "visit_type": "FOLLOW_UP",
                        "value": "" if metric == "mean_score" else "0",
                        "numerator": "",
                        "denominator": "",
                        "value_status": "no_records",
                    }
                )
    return sorted(rows, key=lambda r: (r["slice_id"], r["metric_id"], r["period_start"]))


def compute_reference(cases) -> dict:
    demo_manifest, demo_payloads = demo_bundle(cases)
    histories = history_bundles(cases)
    scenarios = {
        name: run_outcome(*scenario_bundle(cases, name, spec, index))
        for index, (name, spec) in enumerate(cases["acquisition_scenarios"].items())
    }
    demo_members = {item["source"]: item for item in demo_manifest["snapshot_sets"][0]["members"]}
    reports = reference_reports(demo_manifest, demo_payloads)
    facility_reports = reference_reports(*facility_date_bundle(cases))
    pit_case = point_in_time_case(cases["point_in_time"])
    label_document = label_cases(cases["labels"])
    history_rows = derive_history(histories)
    return {
        "acquisition": {
            "demo_sources": {
                source: {
                    "payload_sha256": item["payload_sha256"],
                    "bytes": item["bytes"],
                    "parsed_rows": item["corroboration"]["count_before"],
                }
                for source, item in demo_members.items()
            },
            "demo_content_set_digest": content_set_digest(demo_manifest),
            "unchanged_content_set_digest": content_set_digest(unchanged_bundle(cases)[0]),
            "scenarios": scenarios,
        },
        "warehouse_metric": {
            "demo": {key: value for key, value in reports.items()},
            "facility_date": {
                "inspection_monthly": facility_reports["inspection_monthly"],
                "facility_month_activity": facility_reports["facility_month_activity"],
            },
        },
        "history": {
            "columns": list(HISTORY_COLUMNS),
            "visit_version": [[row[column] for column in HISTORY_COLUMNS] for row in history_rows],
            "change_kinds": {
                kind: sum(r["change_kind"] == kind for r in history_rows)
                for kind in ("ADDED", "CORRECTED", "ABSENT", "RETURNED", "KEY_REASSIGNED")
            },
        },
        "step4": step4_expectations(cases, histories),
        "public": {"inspection_monthly": public_rows(reports)},
        "point_in_time": point_in_time_reference(pit_case),
        "labels": labels_reference(label_document),
        "evaluation": evaluation_reference(cases["evaluation"]),
        "disclosure": disclosure_reference(cases["disclosure"]),
    }


# --------------------------------------------------------------------------- export

PROTOCOL_FIXTURE = """protocol_id = "fixture-next-routine"
timezone = "America/New_York"
origin_rule = "monthly_first"
scoring_lead_minutes = 15
horizon_days = 180
grace_days = 28
threshold_below = 96
material_gap_days = 14
returning_lookback_months = 24
routine_types = ["ROUTINE"]
covered_facility_types = []
evidence_mode = "observed_as_of"
assumed_lag_days = 14
feature_spec = "features-v1"
label_version = "labels-v1"
review_capacity_fraction = 0.05
bootstrap_replicates = 2000
bootstrap_seed = 20270101
logit_clip = 1e-6
"""

EXPORT_README = """# Exported fixtures

Generated by `check_examples.py --export`. Regenerate rather than edit.

| Path | Step | Contents |
| --- | --- | --- |
| demo/ | 1-3, 9, 10 | The 30-facility fixture; copy it to tests/fixtures/demo/. |
| facility_date/ | 3 | Two visits and two violations for one facility on one date. |
| scenarios/<name>/ | 2 | Acceptance cases; outcomes in expected.json under acquisition.scenarios. |
| scenarios/unchanged_observation/ | 2 | The demo bytes under new snapshot IDs, a week later. |
| history/t1 ... t8/ | 4 | Weekly captures; expected rows in expected.json under history. |
| research/point_in_time_case.json | 7 | Releases, versions and origins for the as-of query. |
| research/label_cases.json | 8 | One facility per case: versions, evidence records and capture times. |
| research/evaluation_cases.json | 8 | Prediction rows for the metric cases. |
| research/protocol_fixture.toml | 7-8 | A protocol in the contract format. |
| disclosure/disclosure_cases.json | 9 | Delta and hierarchy cases. |
| expected.json | all | Every expected result. |

For --compare, write a JSON object with any of point_in_time, labels, evaluation and disclosure,
each shaped like the same group in expected.json.
"""


def write_bundle(directory: Path, manifest, payloads) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in payloads.items():
        (directory / name).write_bytes(data)
    write_json(directory / "input_manifest.json", manifest)


def export(target: Path, cases, expected) -> None:
    if target.exists():
        raise SystemExit(f"{target} already exists; choose a new directory")
    scratch = Path(tempfile.mkdtemp(prefix="wake-export-"))
    try:
        root = scratch / "export"
        write_bundle(root / "demo", *demo_bundle(cases))
        write_bundle(root / "facility_date", *facility_date_bundle(cases))
        for index, (name, spec) in enumerate(cases["acquisition_scenarios"].items()):
            write_bundle(root / "scenarios" / name, *scenario_bundle(cases, name, spec, index))
        write_bundle(root / "scenarios" / "unchanged_observation", *unchanged_bundle(cases))
        for label, (manifest, payloads) in history_bundles(cases):
            write_bundle(root / "history" / label, manifest, payloads)
        write_json(root / "research" / "point_in_time_case.json", point_in_time_case(cases["point_in_time"]))
        write_json(root / "research" / "label_cases.json", label_cases(cases["labels"]))
        evaluation = cases["evaluation"]
        write_json(
            root / "research" / "evaluation_cases.json",
            {
                "case_schema": 1,
                "cases": {
                    name: [dict(zip(evaluation["columns"], row)) for row in rows]
                    for name, rows in evaluation["cases"].items()
                },
            },
        )
        (root / "research" / "protocol_fixture.toml").write_text(PROTOCOL_FIXTURE, encoding="utf-8")
        write_json(root / "disclosure" / "disclosure_cases.json", {"case_schema": 1, **cases["disclosure"]})
        write_json(root / "expected.json", expected)
        (root / "README.md").write_text(EXPORT_README, encoding="utf-8")
        shutil.copytree(root, target)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


# --------------------------------------------------------------------------- acceptance harness


class Checks:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passed = 0

    def ok(self, condition: bool, message: str) -> bool:
        if condition:
            self.passed += 1
        else:
            self.failures.append(message)
            print(f"  FAIL {message}", file=sys.stderr)
        return condition

    def equal(self, observed, expected, message: str) -> bool:
        return self.ok(observed == expected, f"{message}: expected {expected!r}, found {observed!r}")


class App:
    def __init__(self, cli: str) -> None:
        self.base = shlex.split(cli)

    def environment(self, clock=None, failpoint=None) -> dict:
        env = dict(os.environ)
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env[name] = "http://127.0.0.1:9"
        env.update({"NO_PROXY": "", "no_proxy": "", "UV_OFFLINE": "1", "WAKE_TEST_HOOKS": "1"})
        env.pop("WAKE_CLOCK", None)
        env.pop("WAKE_FAILPOINT", None)
        if clock:
            env["WAKE_CLOCK"] = clock
        if failpoint:
            env["WAKE_FAILPOINT"] = failpoint
        return env

    def run(self, *args, clock=None, failpoint=None, timeout=600) -> subprocess.CompletedProcess:
        command = self.base + [str(arg) for arg in args]
        print(f"  $ {' '.join(shlex.quote(part) for part in command)}", file=sys.stderr)
        return subprocess.run(
            command, env=self.environment(clock, failpoint), capture_output=True, text=True, timeout=timeout
        )

    def start(self, *args, clock=None, failpoint=None) -> subprocess.Popen:
        command = self.base + [str(arg) for arg in args]
        print(f"  $ {' '.join(shlex.quote(part) for part in command)} &", file=sys.stderr)
        return subprocess.Popen(
            command, env=self.environment(clock, failpoint), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )


def receipt_dirs(workspace: Path) -> set[str]:
    folder = workspace / "private" / "receipts"
    return {path.name for path in folder.iterdir() if path.is_dir()} if folder.is_dir() else set()


def new_receipt(workspace: Path, before: set[str], checks: Checks, label: str) -> dict:
    added = sorted(receipt_dirs(workspace) - before)
    if not checks.ok(len(added) == 1, f"{label}: exactly one new run receipt (found {len(added)})"):
        return {}
    path = workspace / "private" / "receipts" / added[0] / "run.json"
    return read_json(path) if checks.ok(path.is_file(), f"{label}: {path} exists") else {}


def source_receipts(workspace: Path, run_id: str) -> dict:
    folder = workspace / "private" / "receipts" / run_id / "sources"
    if not folder.is_dir():
        return {}
    return {path.stem: read_json(path) for path in folder.glob("*.json")}


def read_csv_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def read_parquet(path: Path) -> list[dict]:
    try:
        import duckdb  # noqa: PLC0415 - only needed for --accept
    except ImportError as error:
        raise SystemExit("--accept needs duckdb to read Parquet; run it inside the project environment") from error
    connection = duckdb.connect()
    try:
        connection.execute("SET TimeZone = 'UTC'")
        schema = connection.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()
        # Timestamps with time zone come back as text, so reading needs no pytz.
        select = ", ".join(
            f'CAST("{name}" AS VARCHAR) AS "{name}"' if "TIME ZONE" in kind.upper() else f'"{name}"'
            for name, kind, *_ in schema
        )
        cursor = connection.execute(f"SELECT {select} FROM read_parquet(?)", [str(path)])
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]
    finally:
        connection.close()


def compare_report(checks: Checks, observed: list[dict], expected: list[dict], keys, label: str) -> None:
    index = {tuple(str(row.get(key, "")) for key in keys): row for row in observed}
    checks.equal(len(observed), len(expected), f"{label}: row count")
    for row in expected:
        key = tuple(row[name] for name in keys)
        found = index.get(key)
        if not checks.ok(found is not None, f"{label}: row {key} present"):
            continue
        for column, value in row.items():
            checks.ok(
                column in found and cells_equal(value, found[column] or ""),
                f"{label}: {key} {column} expected {value!r}, found {found.get(column)!r}",
            )


def current_release(workspace: Path, checks: Checks, label: str) -> tuple[str | None, Path | None]:
    pointer = workspace / "private" / "current.json"
    if not checks.ok(pointer.is_file(), f"{label}: private/current.json exists"):
        return None, None
    release_id = read_json(pointer).get("data_release_id")
    folder = workspace / "private" / "releases" / str(release_id)
    checks.ok(folder.is_dir(), f"{label}: release folder for {release_id} exists")
    return release_id, folder


def verify_release_files(checks: Checks, folder: Path, label: str) -> dict:
    manifest_path = folder / "manifest.json"
    if not checks.ok(manifest_path.is_file(), f"{label}: manifest.json exists"):
        return {}
    manifest = read_json(manifest_path)
    for relative, digest in sorted(manifest.get("files", {}).items()):
        path = folder / relative
        checks.ok(path.is_file() and file_sha256(path) == digest, f"{label}: {relative} matches its manifest digest")
    return manifest


def accept_step1(app: App, inputs: Path, work: Path, expected, checks: Checks) -> None:
    workspace = work / "step1"
    manifest_path = inputs / "demo" / "input_manifest.json"
    manifest = read_json(manifest_path)
    result = app.run("run", "--profile", "fixture", "--input-manifest", manifest_path, "--workspace", workspace)
    checks.equal(result.returncode, 0, "fixture run exit code")
    receipt = new_receipt(workspace, set(), checks, "fixture run")
    if receipt:
        checks.equal(receipt.get("status"), "COMPLETED", "run status")
        checks.equal(receipt.get("profile"), "fixture", "run profile")
        checks.equal(receipt.get("command"), "run", "run command")
        checks.equal(receipt.get("run_seq"), 1, "run_seq")
        checks.equal(receipt.get("exit_code"), 0, "receipt exit_code")
        checks.equal(receipt.get("input_manifest_sha256"), file_sha256(manifest_path), "input_manifest_sha256")
        checks.equal(
            receipt.get("snapshot_ids"),
            [m["snapshot_id"] for m in manifest["snapshot_sets"][0]["members"]],
            "snapshot_ids",
        )
        checks.equal(receipt.get("new_observations"), 3, "new_observations")
        checks.equal(
            receipt.get("content_set_digest"), expected["acquisition"]["demo_content_set_digest"], "content_set_digest"
        )
        sources = source_receipts(workspace, receipt.get("run_id", ""))
        checks.equal(sorted(sources), sorted(SOURCES), "one source receipt per feed")
        for source, item in expected["acquisition"]["demo_sources"].items():
            got = sources.get(source, {})
            checks.equal(got.get("status"), "ACCEPTED", f"{source} status")
            checks.equal(got.get("payload_sha256"), item["payload_sha256"], f"{source} payload_sha256")
            checks.equal(got.get("bytes"), item["bytes"], f"{source} bytes")
            checks.equal(got.get("parsed_rows"), item["parsed_rows"], f"{source} parsed_rows")
            checks.equal(got.get("completeness_level"), "CORROBORATED", f"{source} completeness_level")
            raw = f"private/raw/sha256/{item['payload_sha256'][:2]}/{item['payload_sha256']}.csv"
            checks.equal(got.get("raw_path"), raw, f"{source} raw_path")
            checks.ok(
                (workspace / raw).is_file() and file_sha256(workspace / raw) == item["payload_sha256"],
                f"{source} raw bytes stored under {raw}",
            )
    bad = app.run("run", "--profile", "no-such-profile", "--workspace", work / "step1-bad-profile")
    checks.equal(bad.returncode, 2, "unknown profile exit code")
    not_a_folder = work / "step1-not-a-folder"
    not_a_folder.write_text("this is a file\n", encoding="utf-8")
    bad = app.run("run", "--profile", "fixture", "--input-manifest", manifest_path, "--workspace", not_a_folder)
    checks.equal(bad.returncode, 2, "workspace that is a file: exit code")


def accept_step2(app: App, inputs: Path, work: Path, expected, checks: Checks) -> None:
    for name, outcome in expected["acquisition"]["scenarios"].items():
        print(f"  scenario {name}", file=sys.stderr)
        workspace = work / "step2" / name
        folder = inputs / "scenarios" / name
        manifest = read_json(folder / "input_manifest.json")
        result = app.run(
            "run", "--profile", "replay", "--input-manifest", folder / "input_manifest.json", "--workspace", workspace
        )
        checks.equal(result.returncode, outcome["exit_code"], f"{name}: exit code")
        receipt = new_receipt(workspace, set(), checks, name)
        if not receipt:
            continue
        checks.equal(receipt.get("status"), outcome["run_status"], f"{name}: run status")
        checks.equal(receipt.get("reason_code"), outcome["reason_code"], f"{name}: run reason_code")
        for warning in outcome["warnings"]:
            checks.ok(warning in (receipt.get("warnings") or []), f"{name}: warning {warning}")
        sources = source_receipts(workspace, receipt.get("run_id", ""))
        for item in manifest["snapshot_sets"][0]["members"]:
            source, want = item["source"], outcome["sources"][item["source"]]
            got = sources.get(source, {})
            checks.equal(got.get("status"), want["status"], f"{name}: {source} status")
            checks.equal(got.get("reason_code"), want["reason_code"], f"{name}: {source} reason_code")
            checks.equal(
                got.get("completeness_level"), want["completeness_level"], f"{name}: {source} completeness_level"
            )
            actual_hash = file_sha256(folder / item["file"])
            stored = workspace / "private" / "raw" / "sha256" / actual_hash[:2] / f"{actual_hash}.csv"
            if want["status"] == "ACCEPTED":
                checks.ok(stored.is_file(), f"{name}: accepted {source} bytes stored")
            else:
                checks.ok(not stored.exists(), f"{name}: rejected {source} bytes kept out of the raw store")
                rejected = workspace / "private" / "receipts" / receipt.get("run_id", "") / "rejected" / f"{source}.csv"
                checks.ok(rejected.is_file(), f"{name}: rejected {source} bytes kept under receipts/<run_id>/rejected/")
        if outcome["run_status"] == "REJECTED":
            checks.ok(not (workspace / "private" / "current.json").exists(), f"{name}: no release from a rejected set")
    workspace = work / "step2" / "unchanged_observation"
    app.run(
        "run",
        "--profile",
        "replay",
        "--input-manifest",
        inputs / "demo" / "input_manifest.json",
        "--workspace",
        workspace,
    )
    before = receipt_dirs(workspace)
    result = app.run(
        "run",
        "--profile",
        "replay",
        "--input-manifest",
        inputs / "scenarios" / "unchanged_observation" / "input_manifest.json",
        "--workspace",
        workspace,
    )
    checks.equal(result.returncode, 0, "unchanged observation: exit code")
    receipt = new_receipt(workspace, before, checks, "unchanged observation")
    if receipt:
        checks.equal(receipt.get("status"), "NO_CHANGE", "unchanged observation: status")
        checks.equal(receipt.get("new_observations"), 3, "unchanged observation: new_observations")
        checks.equal(
            receipt.get("content_set_digest"),
            expected["acquisition"]["demo_content_set_digest"],
            "unchanged observation: content_set_digest",
        )
        for source, got in source_receipts(workspace, receipt.get("run_id", "")).items():
            checks.equal(got.get("new_observation"), True, f"unchanged observation: {source} new_observation")
    raw_files = list((workspace / "private" / "raw").rglob("*.csv")) if (workspace / "private" / "raw").is_dir() else []
    checks.equal(len(raw_files), 3, "unchanged observation: raw store still holds 3 payloads")


def accept_step3(app: App, inputs: Path, work: Path, expected, checks: Checks) -> None:
    workspace = work / "step3"
    result = app.run(
        "run",
        "--profile",
        "fixture",
        "--input-manifest",
        inputs / "demo" / "input_manifest.json",
        "--workspace",
        workspace,
    )
    checks.equal(result.returncode, 0, "fixture run exit code")
    receipt = new_receipt(workspace, set(), checks, "fixture run")
    release_id, folder = current_release(workspace, checks, "demo")
    if receipt:
        checks.equal(receipt.get("status"), "COMPLETED", "run status")
        checks.equal(receipt.get("data_release_id"), release_id, "receipt data_release_id matches the pointer")
    if folder is None:
        return
    manifest = verify_release_files(checks, folder, "demo release")
    checks.equal(manifest.get("data_release_id"), release_id, "manifest data_release_id")
    checks.equal(
        manifest.get("content_set_digest"),
        expected["acquisition"]["demo_content_set_digest"],
        "manifest content_set_digest",
    )
    demo = expected["warehouse_metric"]["demo"]
    for report, keys in REPORT_KEYS.items():
        path = folder / "reports" / f"{report}.csv"
        if checks.ok(path.is_file(), f"reports/{report}.csv exists"):
            rows = read_csv_rows(path)
            compare_report(checks, rows, demo[report], keys, f"demo {report}")
            if report == "source_reconciliation":
                for row in rows:
                    parts = ("accepted_rows", "duplicate_rows", "quarantined_rows", "out_of_scope_rows")
                    checks.ok(
                        row.get("parsed_rows", "").isdigit()
                        and all(row.get(part, "").isdigit() for part in parts)
                        and int(row["parsed_rows"]) == sum(int(row[part]) for part in parts),
                        f"{row.get('source')}: parsed = accepted + duplicate + quarantined + out_of_scope",
                    )
    table = folder / "tables" / "dim_facility.parquet"
    if checks.ok(table.is_file(), "tables/dim_facility.parquet exists"):
        ids = sorted(str(row["facility_id"]) for row in read_parquet(table))
        checks.equal(ids, demo["dim_facility_ids"], "dim_facility facility_id values keep leading zeros")
    workspace = work / "step3-facility-date"
    result = app.run(
        "run",
        "--profile",
        "fixture",
        "--input-manifest",
        inputs / "facility_date" / "input_manifest.json",
        "--workspace",
        workspace,
    )
    checks.equal(result.returncode, 0, "facility-date run exit code")
    _, folder = current_release(workspace, checks, "facility_date")
    if folder is not None:
        for report in ("inspection_monthly", "facility_month_activity"):
            path = folder / "reports" / f"{report}.csv"
            if checks.ok(path.is_file(), f"facility_date reports/{report}.csv exists"):
                compare_report(
                    checks,
                    read_csv_rows(path),
                    expected["warehouse_metric"]["facility_date"][report],
                    REPORT_KEYS[report],
                    f"facility_date {report}",
                )


def release_dirs(workspace: Path) -> set[str]:
    folder = workspace / "private" / "releases"
    return {p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")} if folder.is_dir() else set()


def accept_step4(app: App, inputs: Path, work: Path, expected, cases, checks: Checks) -> None:
    workspace = work / "step4"
    plan = cases["step4_sequence"]
    outcomes = {item["run"]: item for item in expected["step4"]}
    receipts: dict[int, dict] = {}
    exit_codes: dict[int, int] = {}
    background = None
    for step in plan:
        number = step["run"]
        manifest = inputs / "history" / step["capture"] / "input_manifest.json"
        args = ("run", "--profile", "fixture", "--input-manifest", manifest, "--workspace", workspace)
        before, releases_before = receipt_dirs(workspace), release_dirs(workspace)
        if step.get("background"):
            process = app.start(*args, clock=step["clock"], failpoint=step.get("failpoint"))
            background = (number, process, before)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                fresh = [
                    workspace / "private" / "receipts" / name / "run.json" for name in receipt_dirs(workspace) - before
                ]
                if any(path.is_file() and read_json(path).get("status") == "STARTED" for path in fresh):
                    break
                time.sleep(0.2)
            else:
                checks.ok(False, f"run {number}: a STARTED receipt appears while the lock is held")
            continue
        result = app.run(*args, clock=step["clock"], failpoint=step.get("failpoint"))
        exit_codes[number] = result.returncode
        receipts[number] = new_receipt(workspace, before, checks, f"run {number}")
        if background is not None:
            previous, process, previous_before = background
            process.wait(timeout=180)
            exit_codes[previous] = process.returncode
            added = sorted(receipt_dirs(workspace) - previous_before - {receipts[number].get("run_id", "")})
            if checks.ok(len(added) == 1, f"run {previous}: one receipt"):
                receipts[previous] = read_json(workspace / "private" / "receipts" / added[0] / "run.json")
            background = None
        if step.get("then") == "corrupt_installed_release":
            installed = sorted(release_dirs(workspace) - releases_before)
            if checks.ok(len(installed) == 1, f"run {number}: one newly installed release"):
                folder = workspace / "private" / "releases" / installed[0]
                target = folder / sorted(read_json(folder / "manifest.json").get("files", {}))[0]
                with target.open("ab") as stream:
                    stream.write(b"corrupted by the acceptance harness\n")
    labels: dict[str, str] = {}
    for number in sorted(outcomes):
        want, got = outcomes[number], receipts.get(number, {})
        checks.equal(exit_codes.get(number), want["exit_code"], f"run {number}: exit code")
        checks.equal(got.get("status"), want["status"], f"run {number}: status")
        if want.get("failpoint"):
            checks.equal(got.get("failpoint"), want["failpoint"], f"run {number}: failpoint recorded")
        if want["status"] == "SKIPPED_BUSY":
            checks.equal(got.get("run_seq"), None, f"run {number}: run_seq is null")
        if want["status"] not in ("COMPLETED", "NO_CHANGE"):
            continue
        checks.equal(got.get("new_observations"), want["new_observations"], f"run {number}: new_observations")
        checks.equal(
            got.get("history_position_max"), want["history_position_max"], f"run {number}: history_position_max"
        )
        for side in ("before", "after"):
            symbol, actual = want[f"pointer_{side}"], got.get(f"private_pointer_{side}")
            if symbol is None:
                checks.equal(actual, None, f"run {number}: private_pointer_{side}")
            elif symbol in labels:
                checks.equal(actual, labels[symbol], f"run {number}: private_pointer_{side} is {symbol}")
            else:
                labels[symbol] = actual
        for warning in want["warnings"]:
            checks.ok(warning in (got.get("warnings") or []), f"run {number}: warning {warning}")
        actions = sorted((item.get("action"), item.get("run_id")) for item in got.get("recovered_runs") or [])
        wanted = sorted((item["action"], receipts.get(item["run"], {}).get("run_id")) for item in want["recovered"])
        checks.equal(actions, wanted, f"run {number}: recovered_runs")
    plan = {item["run"]: item for item in cases["step4_sequence"]}
    distinct = [labels.get(f"R-{label}") for label in ("t1", "t3", "t4", "t5", "t6", "t7", "t8")]
    checks.ok(None not in distinct and len(set(distinct)) == len(distinct), "seven distinct releases R-t1 ... R-t8")
    for want in outcomes.values():
        if want["status"] == "COMPLETED" and want["pointer_after"] != want["pointer_before"]:
            release = labels.get(want["pointer_after"])
            ready_path = workspace / "private" / "releases" / str(release) / "ready.json"
            if checks.ok(ready_path.is_file(), f"{want['pointer_after']}: ready.json exists"):
                ready = read_json(ready_path)
                checks.equal(ready.get("repaired"), False, f"{want['pointer_after']}: ready.json repaired")
                checks.equal(ready.get("ready_at_utc"), want["clock"], f"{want['pointer_after']}: ready_at_utc")
    repaired = workspace / "private" / "releases" / str(labels.get("R-t5")) / "ready.json"
    if checks.ok(repaired.is_file(), "R-t5: ready.json written by recovery"):
        ready = read_json(repaired)
        checks.equal(ready.get("repaired"), True, "R-t5: ready.json repaired")
        checks.equal(ready.get("ready_at_utc"), plan[9]["clock"], "R-t5: ready_at_utc is the recovering run's clock")
    failed = workspace / "private" / "releases" / ".failed"
    entries = sorted(p.name for p in failed.iterdir()) if failed.is_dir() else []
    checks.ok(
        len(entries) == 1 and entries[0].startswith(f"{labels.get('R-t4')}-"),
        f"one quarantined copy of R-t4 under releases/.failed/ (found {entries})",
    )
    release_id, folder = current_release(workspace, checks, "after t8")
    checks.equal(release_id, labels.get("R-t8"), "current release is R-t8")
    if folder is not None:
        verify_release_files(checks, folder, "R-t8")
        path = folder / "history" / "visit_version.parquet"
        if checks.ok(path.is_file(), "history/visit_version.parquet exists"):

            def normalize(row):
                values = []
                for column in HISTORY_COLUMNS:
                    value = row.get(column)
                    if column == "score" and value is not None:
                        value = money(Decimal(str(value)), "0.01")
                    elif column == "event_date" and value is not None:
                        value = str(value)[:10]
                    elif isinstance(value, int) and not isinstance(value, bool):
                        value = int(value)
                    else:
                        value = None if value is None else str(value)
                    values.append(value)
                return tuple(values)

            observed = sorted(map(normalize, read_parquet(path)), key=str)
            wanted = sorted(
                (
                    normalize(dict(zip(expected["history"]["columns"], row)))
                    for row in expected["history"]["visit_version"]
                ),
                key=str,
            )
            checks.equal(len(observed), len(wanted), "visit_version row count")
            missing = [row for row in wanted if row not in observed]
            extra = [row for row in observed if row not in wanted]
            checks.ok(
                not missing and not extra, f"visit_version rows match (missing {missing[:3]}, unexpected {extra[:3]})"
            )


def public_values(path: Path) -> tuple[set[str], set[str]]:
    """Return (cell or string values, CSV column names) found in one public file."""
    values: set[str] = set()
    columns: set[str] = set()
    if path.suffix == ".csv":
        rows = read_csv_rows(path)
        for row in rows:
            values.update(str(value) for value in row.values())
        with path.open(encoding="utf-8", newline="") as stream:
            columns.update(next(csv.reader(stream), []))
    elif path.suffix == ".json":

        def walk(node):
            if isinstance(node, dict):
                for item in node.values():
                    walk(item)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
            elif node is not None:
                values.add(str(node))

        walk(read_json(path))
    return values, columns


def accept_step9(app: App, inputs: Path, work: Path, expected, checks: Checks) -> None:
    workspace = work / "step9"
    manifest = inputs / "demo" / "input_manifest.json"
    result = app.run("run", "--profile", "fixture", "--input-manifest", manifest, "--workspace", workspace)
    checks.equal(result.returncode, 0, "fixture run exit code")
    private_id, _ = current_release(workspace, checks, "demo")
    pointer_path = workspace / "public" / "current.json"
    if not checks.ok(pointer_path.is_file(), "public/current.json exists"):
        return
    pointer = read_json(pointer_path)
    manifest_path = workspace / "public" / str(pointer.get("manifest"))
    if not checks.ok(manifest_path.is_file(), "public manifest exists"):
        return
    checks.equal(file_sha256(manifest_path), pointer.get("manifest_sha256"), "public manifest_sha256")
    folder = manifest_path.parent
    public_manifest = verify_release_files(checks, folder, "public bundle")
    checks.equal(public_manifest.get("public_release_id"), pointer.get("public_release_id"), "public_release_id")
    checks.equal(public_manifest.get("data_release_id"), private_id, "public bundle cites the current private release")
    rows_path = folder / "csv" / "inspection_monthly.csv"
    if checks.ok(rows_path.is_file(), "csv/inspection_monthly.csv exists"):
        rows = read_csv_rows(rows_path)
        compare_report(
            checks,
            rows,
            expected["public"]["inspection_monthly"],
            ("slice_id", "metric_id", "period_start"),
            "public inspection_monthly",
        )
        checks.ok(
            all(row.get("data_release_id") == private_id for row in rows), "every public row cites the private release"
        )
    facility_ids = set(expected["warehouse_metric"]["demo"]["dim_facility_ids"])
    exposed = set()
    for path in sorted(folder.rglob("*")) + [workspace / "public" / "status.json", pointer_path]:
        if path.is_file() and path.suffix in (".csv", ".json"):
            values, columns = public_values(path)
            exposed |= (values & facility_ids) | ({"facility_id", "visit_key", "inspection_id"} & columns)
    checks.ok(not exposed, f"no facility or visit identifiers in public files (found {sorted(exposed)[:5]})")
    status_path = workspace / "public" / "status.json"
    if checks.ok(status_path.is_file(), "public/status.json exists"):
        status = read_json(status_path)
        for field in (
            "data_vintage_utc",
            "last_attempt_at_utc",
            "last_attempt_status",
            "last_good_at_utc",
            "last_good_public_release_id",
            "schema_version",
            "warning",
        ):
            checks.ok(field in status, f"status.json has {field}")
        checks.equal(
            status.get("last_good_public_release_id"), pointer.get("public_release_id"), "status.json last good release"
        )
    before = receipt_dirs(workspace)
    result = app.run("run", "--profile", "fixture", "--input-manifest", manifest, "--workspace", workspace)
    checks.equal(result.returncode, 0, "second fixture run exit code")
    receipt = new_receipt(workspace, before, checks, "second fixture run")
    if receipt:
        checks.equal(receipt.get("status"), "NO_CHANGE", "second fixture run status")
        checks.equal(receipt.get("public_pointer_after"), pointer.get("public_release_id"), "public pointer unchanged")
    checks.equal(
        read_json(pointer_path).get("public_release_id"),
        pointer.get("public_release_id"),
        "public/current.json unchanged",
    )


def restore_reason(target: Path) -> str | None:
    folder = target / "private" / "receipts"
    if not folder.is_dir():
        return None
    receipts = [read_json(p / "run.json") for p in folder.iterdir() if (p / "run.json").is_file()]
    restores = [r for r in receipts if r.get("command") == "restore"]
    return restores[-1].get("reason_code") if restores else None


def accept_step10(app: App, inputs: Path, work: Path, expected, checks: Checks) -> None:
    workspace, backup = work / "step10", work / "step10-backup"
    app.run(
        "run",
        "--profile",
        "fixture",
        "--input-manifest",
        inputs / "demo" / "input_manifest.json",
        "--workspace",
        workspace,
    )
    source_id, _ = current_release(workspace, checks, "source workspace")
    result = app.run("backup", "--workspace", workspace, "--to", backup)
    checks.equal(result.returncode, 0, "backup exit code")
    manifest_path = backup / "backup_manifest.json"
    if not checks.ok(manifest_path.is_file(), "backup_manifest.json exists"):
        return
    listing = read_json(manifest_path)
    for relative, digest in sorted(listing.get("files", {}).items()):
        checks.ok(
            (backup / relative).is_file() and file_sha256(backup / relative) == digest, f"backup {relative} digest"
        )
    checks.ok(any(path.startswith("private/raw/") for path in listing.get("files", {})), "backup includes raw payloads")
    restored = work / "step10-restored"
    result = app.run("restore", "--from", backup, "--workspace", restored)
    checks.equal(result.returncode, 0, "restore exit code")
    restored_id, _ = current_release(restored, checks, "restored workspace")
    checks.equal(restored_id, source_id, "restored pointer matches the source")
    receipts = (
        [p for p in (restored / "private" / "receipts").iterdir()]
        if (restored / "private" / "receipts").is_dir()
        else []
    )
    report = next((read_json(p / "restore.json") for p in receipts if (p / "restore.json").is_file()), None)
    if checks.ok(report is not None, "restore.json written"):
        names = [check.get("name") for check in report.get("checks", [])]
        checks.equal(
            names, ["files_present", "digests", "pinned_payloads", "releases_verify", "replay"], "restore check order"
        )
        checks.ok(
            all(check.get("status") == "PASS" for check in report.get("checks", [])), "every restore check passed"
        )
        checks.ok(isinstance(report.get("elapsed_seconds"), (int, float)), "restore elapsed_seconds recorded")
    corrupted = work / "step10-backup-corrupted"
    shutil.copytree(backup, corrupted)
    first = sorted(listing["files"])[0]
    with (corrupted / first).open("ab") as stream:
        stream.write(b"x")
    target = work / "step10-restore-corrupted"
    result = app.run("restore", "--from", corrupted, "--workspace", target)
    checks.equal(result.returncode, 4, "restore of a corrupted backup: exit code")
    checks.equal(restore_reason(target), "RESTORE_DIGEST_MISMATCH", "restore of a corrupted backup: reason")
    unpinned = work / "step10-backup-missing-payload"
    shutil.copytree(backup, unpinned)
    raw = sorted(path for path in listing["files"] if path.startswith("private/raw/"))[0]
    (unpinned / raw).unlink()
    trimmed = read_json(unpinned / "backup_manifest.json")
    del trimmed["files"][raw]
    write_json(unpinned / "backup_manifest.json", trimmed)
    target = work / "step10-restore-missing-payload"
    result = app.run("restore", "--from", unpinned, "--workspace", target)
    checks.equal(result.returncode, 4, "restore without a pinned payload: exit code")
    checks.equal(restore_reason(target), "RESTORE_MISSING_PINNED_PAYLOAD", "restore without a pinned payload: reason")
    occupied = work / "step10-occupied"
    occupied.mkdir()
    (occupied / "keep.txt").write_text("existing content\n", encoding="utf-8")
    result = app.run("restore", "--from", backup, "--workspace", occupied)
    checks.equal(result.returncode, 2, "restore into a non-empty folder: exit code")


def accept(step: str, cli: str, keep: bool, cases, expected) -> int:
    root = Path(tempfile.mkdtemp(prefix="wake-accept-"))
    inputs = root / "inputs"
    export(inputs, cases, expected)
    app = App(cli)
    steps = STEPS if step == "all" else (step,)
    failures = 0
    for name in steps:
        print(f"{name}:", file=sys.stderr)
        checks = Checks()
        runner = {
            "step1": accept_step1,
            "step2": accept_step2,
            "step3": accept_step3,
            "step9": accept_step9,
            "step10": accept_step10,
        }.get(name)
        if name == "step4":
            accept_step4(app, inputs, root, expected, cases, checks)
        else:
            runner(app, inputs, root, expected, checks)
        print(f"{name}: {checks.passed} checks passed, {len(checks.failures)} failed", file=sys.stderr)
        failures += len(checks.failures)
    if keep or failures:
        print(f"Workspaces kept in {root}", file=sys.stderr)
    else:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if failures else 0


# --------------------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--export", type=Path, help="write fixture inputs and expected results to a new directory")
    parser.add_argument(
        "--compare", type=Path, help="check golden groups (point_in_time, labels, evaluation, disclosure)"
    )
    parser.add_argument(
        "--accept", choices=STEPS + ("all",), help="run a step's command sequence and check its artifacts"
    )
    parser.add_argument("--cli", help="command that starts the application, for example '.venv/bin/wake-inspections'")
    parser.add_argument("--keep", action="store_true", help="keep --accept workspaces after a pass")
    args = parser.parse_args()
    if args.accept and not args.cli:
        parser.error("--accept needs --cli")
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    computed = compute_reference(cases)
    problems = differences(cases["expected"], computed)
    if problems:
        raise SystemExit("Reference calculations differ from REFERENCE_CASES.json:\n  " + "\n  ".join(problems[:25]))
    print(f"Verified {len(computed)} reference groups against REFERENCE_CASES.json.", file=sys.stderr)
    if args.export:
        export(args.export, cases, computed)
        print(f"Exported fixtures and expected results to {args.export}", file=sys.stderr)
    if args.compare:
        observed = read_json(args.compare)
        if not isinstance(observed, dict) or not observed or set(observed) - set(GOLDEN_GROUPS):
            raise SystemExit(f"Supply a nonempty object with any of these groups: {', '.join(GOLDEN_GROUPS)}")
        problems = [
            problem for group in observed for problem in differences(computed[group], observed[group], f"$.{group}")
        ]
        if problems:
            raise SystemExit("Results differ from the expected values:\n  " + "\n  ".join(problems[:40]))
        print(f"Compared {len(observed)} golden groups: {', '.join(sorted(observed))}.", file=sys.stderr)
    if args.accept:
        sys.exit(accept(args.accept, args.cli, args.keep, cases, computed))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"{type(error).__name__}: {error}")
