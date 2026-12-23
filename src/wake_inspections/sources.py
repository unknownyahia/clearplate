"""Source acceptance: the 13 ordered checks, row parsing and row dispositions (CONTRACTS section 5)."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb

from .manifest import Member
from .util import canon_name, connect, sha256_bytes, sql_quote

MEMBER_LIMIT = 512 * 1024 * 1024
SET_LIMIT = 1024 * 1024 * 1024
BOM = b"\xef\xbb\xbf"

REQUIRED = {
    "inspections": ("objectid", "hsisid", "date", "score", "type"),
    "violations": ("objectid", "hsisid", "inspectdate", "violationcode"),
    "inventory": ("objectid", "hsisid", "facilitytype"),
}
# Columns kept after the strict parse; everything else only contributes to the row hash.
KEPT = {
    "inspections": ("objectid", "hsisid", "date", "score", "type"),
    "violations": (
        "objectid",
        "hsisid",
        "inspectdate",
        "violationcode",
        "severity",
        "observationtype",
        "cdcriskfactor",
        "questionno",
        "shortdesc",
        "violationtype",
        "pointvalue",
    ),
    "inventory": ("objectid", "hsisid", "facilitytype", "city", "postalcode"),
}
VISIT_TYPES = {"1 - INSPECTION": "ROUTINE", "2 - RE-INSPECTION": "FOLLOW_UP"}
DATE_FORMS = (
    re.compile(r"(\d{4})-(\d{2})-(\d{2})"),
    re.compile(r"(\d{4})/(\d{2})/(\d{2})"),
    re.compile(r"(\d{4})/(\d{2})/(\d{2}) 00:00:00\+00"),
)
SCORE_RE = re.compile(r"\d{1,3}(\.\d{1,2})?")


@dataclass
class Outcome:
    """Result of the acceptance checks for one member."""

    reason_code: str | None
    parsed_rows: int | None = None
    loaded_rows: int | None = None
    completeness_level: str | None = None
    header: list[str] = field(default_factory=list)
    records: list[tuple] = field(default_factory=list)  # KEPT columns per record, '' when absent
    row_hashes: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return self.reason_code is None


def _strict_parse(source: str, text: str):
    """Strict csv parse of the whole payload. Returns (header, records, hashes, width_ok) or raises csv.Error."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header = next(reader, None)
    if header is None:
        return None, [], [], True
    names = [canon_name(name) for name in header]
    positions = [names.index(column) if column in names else None for column in KEPT[source]]
    records, hashes, width_ok = [], [], True
    for raw in reader:
        if len(raw) != len(header):
            width_ok = False
            continue
        records.append(tuple("" if p is None else raw[p] for p in positions))
        hashes.append(hashlib.blake2b("\x1f".join(raw).encode("utf-8"), digest_size=16).hexdigest())
    return header, records, hashes, width_ok


def duckdb_loaded_rows(path: Path, width: int) -> int:
    """Check 13: rows DuckDB loads under the pinned dialect (all VARCHAR, no detection, no parallelism)."""
    columns = "{" + ", ".join(f"'c{i}': 'VARCHAR'" for i in range(width)) + "}"
    con = connect()
    try:
        return int(
            con.execute(
                f"SELECT count(*) FROM read_csv({sql_quote(str(path))}, header = true, delim = ',', quote = '\"', "
                f"escape = '\"', auto_detect = false, all_varchar = true, parallel = false, columns = {columns})"
            ).fetchone()[0]
        )
    except duckdb.Error:
        return -1
    finally:
        con.close()


def check_member(payload: bytes | None, member: Member, set_bytes: int, scratch: Path) -> Outcome:
    """Run the 13 ordered checks; the first failure sets the reason code."""
    if payload is None:
        return Outcome("MANIFEST_PAYLOAD_MISSING")
    if len(payload) != member.bytes or sha256_bytes(payload) != member.payload_sha256:
        return Outcome("MANIFEST_HASH_MISMATCH")
    if len(payload) > MEMBER_LIMIT or set_bytes > SET_LIMIT:
        return Outcome("SOURCE_BYTE_LIMIT")
    body = payload[3:] if payload.startswith(BOM) else payload
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Outcome("CSV_ENCODING")
    if text and not text.endswith("\n"):
        return Outcome("CSV_MISSING_TERMINATOR")
    try:
        header, records, hashes, width_ok = _strict_parse(member.source, text)
    except csv.Error:
        return Outcome("CSV_PARSE")
    del text
    if header is None:
        return Outcome("CSV_HEADER_MISSING_REQUIRED")
    names = [canon_name(name) for name in header]
    if len(set(names)) != len(names):
        return Outcome("CSV_HEADER_DUPLICATE", header=header)
    if not set(REQUIRED[member.source]) <= set(names):
        return Outcome("CSV_HEADER_MISSING_REQUIRED", header=header)
    if not width_ok:
        return Outcome("CSV_ROW_WIDTH", header=header)
    parsed = len(records)
    if parsed == 0:
        return Outcome("CSV_EMPTY", parsed_rows=0, header=header)
    if member.method != "none":
        if member.count_before != member.count_after:
            return Outcome("COMPLETENESS_SOURCE_CHANGED_DURING_PULL", parsed_rows=parsed, header=header)
        if parsed != member.count_before:
            return Outcome("COMPLETENESS_COUNT_MISMATCH", parsed_rows=parsed, header=header)
    scratch.mkdir(parents=True, exist_ok=True)
    load_path = scratch / f"{member.source}.csv"
    load_path.write_bytes(payload)
    loaded = duckdb_loaded_rows(load_path, len(header))
    load_path.unlink(missing_ok=True)
    if loaded != parsed:
        return Outcome("LOAD_COUNT_MISMATCH", parsed_rows=parsed, loaded_rows=loaded, header=header)
    level = "STRUCTURAL_ONLY" if member.method == "none" else "CORROBORATED"
    return Outcome(None, parsed, loaded, level, header, records, hashes)


# ----------------------------------------------------------------------------- row parsing


def civil_date(text: str) -> str | None:
    value = text.strip()
    for pattern in DATE_FORMS:
        match = pattern.fullmatch(value)
        if match:
            try:
                return date(*map(int, match.groups())).isoformat()
            except ValueError:
                return None
    return None


def parse_score(text: str) -> tuple[Decimal | None, str]:
    value = text.strip()
    if not value:
        return None, "BLANK"
    if not SCORE_RE.fullmatch(value) or not Decimal(0) <= Decimal(value) <= Decimal(100):
        return None, "INVALID"
    return Decimal(value), "SCORED"


def parse_points(text: str) -> str | None:
    """Points taken off for one violation row, as a decimal string, or None when blank or not a number."""
    value = text.strip()
    if not value or not re.fullmatch(r"-?\d{1,3}(\.\d{1,2})?", value):
        return None
    return value


def canonical_visit_type(raw: str) -> str:
    raw = raw.strip()
    return VISIT_TYPES.get(raw, "OTHER" if raw else "UNKNOWN")


def parse_rows(source: str, outcome: Outcome) -> list[dict]:
    """Typed rows with a quarantine reason (or None) per record, in source order (ordinal from 1)."""
    rows = []
    for ordinal, (values, row_hash) in enumerate(zip(outcome.records, outcome.row_hashes, strict=True), 1):
        item = dict(zip(KEPT[source], values, strict=True))
        row = {
            "ordinal": ordinal,
            "facility_id": item["hsisid"].strip(),
            "record_id": item["objectid"].strip(),
            "row_hash": row_hash,
        }
        reason = None
        if not row["facility_id"]:
            reason = "MISSING_FACILITY_ID"
        elif not row["record_id"]:
            reason = "MISSING_RECORD_ID"
        if source == "inspections":
            row["event_date"] = civil_date(item["date"])
            row["score"], row["score_status"] = parse_score(item["score"])
            row["score_text"] = item["score"].strip()
            row["visit_type_raw"] = item["type"].strip()
            row["visit_type"] = canonical_visit_type(item["type"])
        elif source == "violations":
            row["event_date"] = civil_date(item["inspectdate"])
            code = item["violationcode"].strip()
            row["violation_code"], row["code_status"] = (code, "KNOWN") if code else (None, "MISSING_CODE")
            row["severity"] = item["severity"].strip() or None
            row["observation_type"] = item["observationtype"].strip() or None
            row["cdc_risk_factor"] = item["cdcriskfactor"].strip() or None
            item_number = item["questionno"].strip()
            row["form_item"] = int(item_number) if re.fullmatch(r"[0-9]{1,3}", item_number) else None
            row["item_text"] = " ".join(item["shortdesc"].split()) or None
            row["outcome_code"] = item["violationtype"].strip().upper() or None
            row["points"] = parse_points(item["pointvalue"])
        else:
            row["facility_type"] = item["facilitytype"].strip() or None
            row["city"] = item["city"].strip() or None
            row["postal_code"] = item["postalcode"].strip() or None
        if reason is None and source != "inventory" and row["event_date"] is None:
            reason = "INVALID_EVENT_DATE"
        if reason is None and source == "inspections" and row["score_status"] == "INVALID":
            reason = "INVALID_SCORE"
        row["reason"] = reason
        rows.append(row)
    return rows


@dataclass
class Dispositions:
    accepted: list[dict]
    counts: dict[str, int]
    records: list[dict]  # one per parsed row: ordinal, disposition, reason_code, record_key


def dispositions(source: str, rows: list[dict]) -> Dispositions:
    """ACCEPTED, DUPLICATE (identical row under the same key; lowest ordinal wins) or QUARANTINED.

    The key is OBJECTID for event sources and the facility ID for the inventory. Different rows that
    share a key are all quarantined with CONFLICTING_KEY. parsed = accepted + duplicate + quarantined.
    """
    counts = {
        "parsed_rows": len(rows),
        "accepted_rows": 0,
        "duplicate_rows": 0,
        "quarantined_rows": 0,
        "out_of_scope_rows": 0,
    }
    records: dict[int, dict] = {}
    groups: dict[str, list[dict]] = {}
    for row in rows:
        key = row["facility_id"] if source == "inventory" else row["record_id"]
        if row["reason"]:
            counts["quarantined_rows"] += 1
            records[row["ordinal"]] = {"disposition": "QUARANTINED", "reason_code": row["reason"], "record_key": key}
            continue
        groups.setdefault(key, []).append(row)
    accepted = []
    for key, members in groups.items():
        if len({member["row_hash"] for member in members}) > 1:
            counts["quarantined_rows"] += len(members)
            for member in members:
                records[member["ordinal"]] = {
                    "disposition": "QUARANTINED",
                    "reason_code": "CONFLICTING_KEY",
                    "record_key": key,
                }
            continue
        first = min(members, key=lambda member: member["ordinal"])
        accepted.append(first)
        counts["accepted_rows"] += 1
        counts["duplicate_rows"] += len(members) - 1
        for member in members:
            records[member["ordinal"]] = {
                "disposition": "ACCEPTED" if member is first else "DUPLICATE",
                "reason_code": None,
                "record_key": key,
            }
    accepted.sort(key=lambda row: row["ordinal"])
    ordered = [{"ordinal": ordinal, **records[ordinal]} for ordinal in sorted(records)]
    return Dispositions(accepted, counts, ordered)


def analyze_payload(source: str, payload: bytes) -> Outcome:
    """Strict parse of stored bytes that were accepted before (used by restore's replay check)."""
    body = payload[3:] if payload.startswith(BOM) else payload
    header, records, hashes, width_ok = _strict_parse(source, body.decode("utf-8"))
    if header is None or not width_ok:
        return Outcome("CSV_PARSE")
    return Outcome(None, len(records), len(records), None, header, records, hashes)
