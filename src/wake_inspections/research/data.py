"""Point-in-time inputs for research: the pin, the as-of query, the event-order view and evidence records."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb

from ..catalog import ts
from ..util import local_midnight_utc, parse_utc, read_json, sql_quote, utc_text
from .protocol import Protocol

AS_OF_SQL = f"""
WITH latest AS (
  SELECT v.*,
         row_number() OVER (PARTITION BY v.visit_key ORDER BY v.version_seq DESC) AS rn
  FROM admissible_visit_versions v
  WHERE v.history_position <= $pinned_history_position
)
SELECT visit_key, version_seq, history_position, {ts("ready_at_utc")} AS ready_at_utc, state, facility_id,
       CAST(event_date AS VARCHAR) AS event_date, visit_type, CAST(score AS VARCHAR) AS score, score_status
FROM latest
WHERE rn = 1
  AND event_date < $origin_date
ORDER BY visit_key
"""
VERSION_FIELDS = (
    "visit_key",
    "version_seq",
    "history_position",
    "ready_at_utc",
    "state",
    "facility_id",
    "event_date",
    "visit_type",
    "score",
    "score_status",
)


@dataclass(frozen=True)
class Pin:
    release_id: str | None
    history_position: int
    scoring_started_at_utc: str


def pinned_position(con: duckdb.DuckDBPyConnection, started_at_utc: str) -> tuple[str | None, int]:
    """The latest release that became ready strictly before scoring started (position 0 when none)."""
    row = con.execute(
        "SELECT data_release_id, history_position_max FROM control.release "
        "WHERE ready_at_utc IS NOT NULL AND ready_at_utc < CAST(? AS TIMESTAMPTZ) "
        "ORDER BY history_position_max DESC, ready_at_utc DESC LIMIT 1",
        [started_at_utc],
    ).fetchone()
    return (row[0], int(row[1])) if row else (None, 0)


def as_of_versions(con: duckdb.DuckDBPyConnection, origin: date, pinned: int) -> list[dict]:
    """CONTRACTS section 10: rank each visit_key before filtering on state or date.

    Returns the latest version of every visit dated before the origin, whatever its state; callers
    keep PRESENT rows for features and use AMBIGUOUS rows for eligibility.
    """
    rows = con.execute(
        AS_OF_SQL.replace("$pinned_history_position", str(int(pinned))).replace(
            "$origin_date", f"DATE {sql_quote(origin.isoformat())}"
        )
    ).fetchall()
    return [dict(zip(VERSION_FIELDS, row, strict=True)) for row in rows]


def event_order_versions(
    con: duckdb.DuckDBPyConnection, origin: date, available_before: datetime, lag_days: int
) -> list[dict]:
    """The event_order_only view over silver.inspection (the latest snapshot), with an assumed availability lag."""
    rows = con.execute(
        "SELECT snapshot_id, source_row_ordinal, facility_id, CAST(event_date AS VARCHAR), visit_type, "
        "CAST(score AS VARCHAR), score_status FROM silver.inspection "
        "WHERE event_date IS NOT NULL AND facility_id <> '' AND (disposition = 'ACCEPTED' OR score_status = 'INVALID') "
        "AND event_date < ? ORDER BY snapshot_id, source_row_ordinal",
        [origin.isoformat()],
    ).fetchall()
    versions = []
    for snapshot_id, ordinal, facility, event_date, visit_type, score, status in rows:
        ready = local_midnight_utc(date.fromisoformat(event_date) + timedelta(days=lag_days))
        if ready >= available_before:
            continue
        versions.append(
            {
                "visit_key": f"inspections:row:{snapshot_id}:{ordinal}",
                "version_seq": 1,
                "history_position": 0,
                "ready_at_utc": utc_text(ready),
                "state": "PRESENT",
                "facility_id": facility,
                "event_date": event_date,
                "visit_type": visit_type,
                "score": score,
                "score_status": status,
            }
        )
    return versions


def label_versions_observed(con: duckdb.DuckDBPyConnection, facilities: set[str]) -> dict[str, list[dict]]:
    """Every version of every visit that ever named one of these facilities, with its receipt time."""
    rows = con.execute(
        f"""
        SELECT visit_key, version_seq, state, facility_id, CAST(event_date AS VARCHAR), visit_type,
               CAST(score AS VARCHAR), score_status, {ts("received_at_utc")}
        FROM silver.visit_version
        WHERE visit_key IN (SELECT DISTINCT visit_key FROM silver.visit_version WHERE facility_id IN
                            (SELECT unnest(?::VARCHAR[])))
        ORDER BY visit_key, version_seq""",
        [sorted(facilities)],
    ).fetchall()
    by_key: dict[str, list[dict]] = {}
    for key, seq, state, facility, event_date, visit_type, score, status, received in rows:
        by_key.setdefault(key, []).append(
            {
                "visit_key": key,
                "version_seq": int(seq),
                "state": state,
                "facility_id": facility,
                "event_date": event_date,
                "visit_type": visit_type,
                "score": score,
                "score_status": status,
                "observed_at_utc": received,
            }
        )
    return by_key


def label_versions_event_order(
    con: duckdb.DuckDBPyConnection, facilities: set[str], lag_days: int
) -> dict[str, list[dict]]:
    rows = con.execute(
        "SELECT snapshot_id, source_row_ordinal, facility_id, CAST(event_date AS VARCHAR), visit_type, "
        "CAST(score AS VARCHAR), score_status FROM silver.inspection WHERE facility_id IN "
        "(SELECT unnest(?::VARCHAR[])) AND event_date IS NOT NULL "
        "AND (disposition = 'ACCEPTED' OR score_status = 'INVALID')",
        [sorted(facilities)],
    ).fetchall()
    by_key: dict[str, list[dict]] = {}
    for snapshot_id, ordinal, facility, event_date, visit_type, score, status in rows:
        key = f"inspections:row:{snapshot_id}:{ordinal}"
        ready = local_midnight_utc(date.fromisoformat(event_date) + timedelta(days=lag_days))
        by_key[key] = [
            {
                "visit_key": key,
                "version_seq": 1,
                "state": "PRESENT",
                "facility_id": facility,
                "event_date": event_date,
                "visit_type": visit_type,
                "score": score,
                "score_status": status,
                "observed_at_utc": utc_text(ready),
            }
        ]
    return by_key


def corroborated_captures(con: duckdb.DuckDBPyConnection) -> list[str]:
    return [
        row[0]
        for row in con.execute(
            f"SELECT {ts('received_at_utc')} FROM control.snapshot WHERE source = 'inspections' "
            "AND completeness_level = 'CORROBORATED' ORDER BY received_at_utc"
        ).fetchall()
    ]


def evidence_records(protocol_dir: Path) -> list[dict]:
    """Adjudication evidence records (immutable JSON). A record superseded by a later one is dropped."""
    records = []
    folder = protocol_dir / "adjudication"
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            records.append(read_json(path))
    superseded = {record.get("supersedes") for record in records if record.get("supersedes")}
    return [record for record in records if record.get("record_id") not in superseded]


def write_evidence_record(protocol_dir: Path, record: dict) -> Path:
    """Store a new evidence record; existing records are never rewritten."""
    path = protocol_dir / "adjudication" / f"{record['record_id']}.json"
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def pin_time(protocol: Protocol, origin: date, clock: datetime) -> datetime:
    """When the as-of view is taken: now if before the seal deadline, else the start of the scoring window.

    A retrospective (development) origin is therefore computed as if scoring had started when its window opened.
    """
    window_start, window_end = protocol.scoring_window(origin)
    return clock if clock < window_end else window_start


def as_utc(text: str) -> datetime:
    return parse_utc(text)
