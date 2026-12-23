"""The DuckDB catalog private/catalog.duckdb: control tables, silver history and the admissible view (sections 6-8)."""

from __future__ import annotations

from pathlib import Path

import duckdb

from .util import bulk_insert, connect

SCHEMA_VERSION = "1"

VERSION_COLUMNS = {
    "visit_key": "VARCHAR",
    "version_seq": "INTEGER",
    "history_position": "BIGINT",
    "snapshot_id": "VARCHAR",
    "received_at_utc": "TIMESTAMPTZ",
    "change_kind": "VARCHAR",
    "state": "VARCHAR",
    "facility_id": "VARCHAR",
    "event_date": "DATE",
    "visit_type_raw": "VARCHAR",
    "visit_type": "VARCHAR",
    "score": "DECIMAL(5,2)",
    "score_status": "VARCHAR",
    "row_fingerprint": "VARCHAR",
}

INSPECTION_COLUMNS = {
    "snapshot_id": "VARCHAR",
    "source_row_ordinal": "INTEGER",
    "visit_key": "VARCHAR",
    "record_id": "VARCHAR",
    "facility_id": "VARCHAR",
    "event_date": "DATE",
    "visit_type_raw": "VARCHAR",
    "visit_type": "VARCHAR",
    "score": "DECIMAL(5,2)",
    "score_status": "VARCHAR",
    "disposition": "VARCHAR",
}

DDL = [
    "CREATE SCHEMA IF NOT EXISTS control",
    "CREATE SCHEMA IF NOT EXISTS silver",
    "CREATE TABLE IF NOT EXISTS control.meta (key VARCHAR PRIMARY KEY, value VARCHAR)",
    """CREATE TABLE IF NOT EXISTS control.run (
        run_seq BIGINT PRIMARY KEY, run_id VARCHAR UNIQUE, command VARCHAR, profile VARCHAR,
        started_at_utc TIMESTAMPTZ)""",
    """CREATE TABLE IF NOT EXISTS control.snapshot (
        snapshot_id VARCHAR PRIMARY KEY, source VARCHAR NOT NULL, payload_sha256 VARCHAR NOT NULL, bytes BIGINT,
        received_at_utc TIMESTAMPTZ, pull_id VARCHAR, completeness_level VARCHAR, parsed_rows BIGINT,
        first_run_id VARCHAR, raw_path VARCHAR)""",
    """CREATE TABLE IF NOT EXISTS control.history_apply (
        history_position BIGINT PRIMARY KEY, snapshot_set_id VARCHAR UNIQUE NOT NULL, content_set_digest VARCHAR,
        inspections_snapshot_id VARCHAR, key_mode VARCHAR, version_rows BIGINT, applied_by_run_id VARCHAR,
        applied_at_utc TIMESTAMPTZ)""",
    """CREATE TABLE IF NOT EXISTS control.release (
        data_release_id VARCHAR PRIMARY KEY, content_set_digest VARCHAR, history_position_max BIGINT,
        history_digest VARCHAR, built_by_run_id VARCHAR, parent_release_id VARCHAR, installed_at_utc TIMESTAMPTZ,
        ready_at_utc TIMESTAMPTZ, state VARCHAR)""",
    """CREATE TABLE IF NOT EXISTS control.public_release (
        public_release_id VARCHAR PRIMARY KEY, data_release_id VARCHAR, state VARCHAR, staged_by_run_id VARCHAR,
        staged_at_utc TIMESTAMPTZ, published_at_utc TIMESTAMPTZ, approval_id VARCHAR)""",
    """CREATE TABLE IF NOT EXISTS silver.visit_version (
        visit_key VARCHAR NOT NULL, version_seq INTEGER NOT NULL, history_position BIGINT NOT NULL,
        snapshot_id VARCHAR, received_at_utc TIMESTAMPTZ, change_kind VARCHAR, state VARCHAR, facility_id VARCHAR,
        event_date DATE, visit_type_raw VARCHAR, visit_type VARCHAR, score DECIMAL(5,2), score_status VARCHAR,
        row_fingerprint VARCHAR, PRIMARY KEY (visit_key, version_seq))""",
    """CREATE TABLE IF NOT EXISTS silver.inspection (
        snapshot_id VARCHAR, source_row_ordinal INTEGER, visit_key VARCHAR, record_id VARCHAR, facility_id VARCHAR,
        event_date DATE, visit_type_raw VARCHAR, visit_type VARCHAR, score DECIMAL(5,2), score_status VARCHAR,
        disposition VARCHAR)""",
    """CREATE OR REPLACE VIEW admissible_visit_versions AS
        SELECT v.*,
               (SELECT min(r.ready_at_utc)
                  FROM control.release r
                 WHERE r.ready_at_utc IS NOT NULL
                   AND r.history_position_max >= v.history_position) AS ready_at_utc
        FROM silver.visit_version v""",
]

TS = "'%Y-%m-%dT%H:%M:%SZ'"


def ts(column: str) -> str:
    """SQL that renders a TIMESTAMPTZ column as UTC text (no client-side timestamp conversion)."""
    return f"strftime({column}, {TS})"


class Catalog:
    """Thin wrapper over one DuckDB connection; opened only while the writer lock is held."""

    def __init__(self, path: Path, scratch: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.scratch = scratch
        self.con: duckdb.DuckDBPyConnection = connect(path)
        for statement in DDL:
            self.con.execute(statement)
        self.con.execute("INSERT OR IGNORE INTO control.meta VALUES ('schema_version', ?)", [SCHEMA_VERSION])

    def close(self) -> None:
        self.con.close()

    def checkpoint(self) -> None:
        self.con.execute("CHECKPOINT")

    def query(self, sql: str, params=None) -> list[tuple]:
        return self.con.execute(sql, params or []).fetchall()

    def one(self, sql: str, params=None):
        row = self.con.execute(sql, params or []).fetchone()
        return None if row is None else row[0]

    # runs ---------------------------------------------------------------------------------
    def register_run(self, run_id: str, command: str, profile: str | None, started_at: str) -> int:
        seq = int(self.one("SELECT coalesce(max(run_seq), 0) + 1 FROM control.run"))
        self.con.execute(
            "INSERT INTO control.run VALUES (?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            [seq, run_id, command, profile, started_at],
        )
        return seq

    # snapshots ----------------------------------------------------------------------------
    def snapshot_known(self, snapshot_id: str) -> bool:
        return bool(self.one("SELECT count(*) FROM control.snapshot WHERE snapshot_id = ?", [snapshot_id]))

    def record_snapshot(self, member, completeness_level: str, parsed_rows: int, run_id: str, raw_path: str) -> None:
        self.con.execute(
            "INSERT OR IGNORE INTO control.snapshot VALUES (?, ?, ?, ?, CAST(? AS TIMESTAMPTZ), ?, ?, ?, ?, ?)",
            [
                member.snapshot_id,
                member.source,
                member.payload_sha256,
                member.bytes,
                member.received_at_utc,
                member.pull_id,
                completeness_level,
                parsed_rows,
                run_id,
                raw_path,
            ],
        )

    def corroborated_captures(self, source: str = "inspections") -> list[str]:
        rows = self.query(
            f"SELECT {ts('received_at_utc')} FROM control.snapshot WHERE source = ? "
            "AND completeness_level = 'CORROBORATED' ORDER BY received_at_utc",
            [source],
        )
        return [row[0] for row in rows]

    # history ------------------------------------------------------------------------------
    def history_position_max(self) -> int:
        return int(self.one("SELECT coalesce(max(history_position), 0) FROM control.history_apply"))

    def applied_position(self, snapshot_set_id: str) -> int | None:
        value = self.one(
            "SELECT history_position FROM control.history_apply WHERE snapshot_set_id = ?", [snapshot_set_id]
        )
        return None if value is None else int(value)

    def add_apply(
        self,
        position: int,
        snapshot_set_id: str,
        content_set_digest: str,
        inspections_snapshot_id: str,
        key_mode: str,
        version_rows: int,
        run_id: str,
        applied_at: str,
    ) -> None:
        self.con.execute(
            "INSERT INTO control.history_apply VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            [
                position,
                snapshot_set_id,
                content_set_digest,
                inspections_snapshot_id,
                key_mode,
                version_rows,
                run_id,
                applied_at,
            ],
        )

    def applies(self, upto: int) -> list[tuple[int, str]]:
        return [
            (int(p), s)
            for p, s in self.query(
                "SELECT history_position, snapshot_set_id FROM control.history_apply WHERE history_position <= ? "
                "ORDER BY history_position",
                [upto],
            )
        ]

    def latest_versions(self) -> dict[str, dict]:
        cursor = self.con.execute(
            f"""SELECT visit_key, version_seq, history_position, snapshot_id, {ts("received_at_utc")} AS received_at_utc,
                       change_kind, state, facility_id, CAST(event_date AS VARCHAR) AS event_date, visit_type_raw,
                       visit_type, CAST(score AS VARCHAR) AS score, score_status, row_fingerprint
                FROM silver.visit_version
                QUALIFY row_number() OVER (PARTITION BY visit_key ORDER BY version_seq DESC) = 1"""
        )
        names = [item[0] for item in cursor.description]
        return {row[0]: dict(zip(names, row, strict=True)) for row in cursor.fetchall()}

    def insert_versions(self, rows: list[dict]) -> int:
        return bulk_insert(self.con, "silver.visit_version", VERSION_COLUMNS, rows, self.scratch)

    def versions_above(self, position: int) -> bool:
        return bool(self.one("SELECT count(*) FROM silver.visit_version WHERE history_position > ?", [position]))

    def replace_silver_inspection(self, rows: list[dict]) -> int:
        self.con.execute("DELETE FROM silver.inspection")
        return bulk_insert(self.con, "silver.inspection", INSPECTION_COLUMNS, rows, self.scratch)

    # releases -----------------------------------------------------------------------------
    def release(self, release_id: str) -> dict | None:
        cursor = self.con.execute(
            f"""SELECT data_release_id, content_set_digest, history_position_max, history_digest, built_by_run_id,
                       parent_release_id, {ts("installed_at_utc")}, {ts("ready_at_utc")}, state
                FROM control.release WHERE data_release_id = ?""",
            [release_id],
        )
        row = cursor.fetchone()
        if row is None:
            return None
        names = [
            "data_release_id",
            "content_set_digest",
            "history_position_max",
            "history_digest",
            "built_by_run_id",
            "parent_release_id",
            "installed_at_utc",
            "ready_at_utc",
            "state",
        ]
        return dict(zip(names, row, strict=True))

    def upsert_release(self, manifest: dict, installed_at: str, state: str) -> None:
        self.con.execute("DELETE FROM control.release WHERE data_release_id = ?", [manifest["data_release_id"]])
        self.con.execute(
            "INSERT INTO control.release VALUES (?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ), NULL, ?)",
            [
                manifest["data_release_id"],
                manifest["content_set_digest"],
                manifest["history_position_max"],
                manifest["history_digest"],
                manifest["built_by_run_id"],
                manifest.get("parent_release_id"),
                installed_at,
                state,
            ],
        )

    def set_ready(self, release_id: str, ready_at: str) -> None:
        self.con.execute(
            "UPDATE control.release SET ready_at_utc = CAST(? AS TIMESTAMPTZ), state = 'READY' "
            "WHERE data_release_id = ?",
            [ready_at, release_id],
        )
        self.con.execute(
            "UPDATE control.release SET state = 'SUPERSEDED' WHERE state = 'READY' AND data_release_id <> ?",
            [release_id],
        )

    def set_release_state(self, release_id: str, state: str) -> None:
        self.con.execute("UPDATE control.release SET state = ? WHERE data_release_id = ?", [state, release_id])

    def ready_releases(self) -> list[dict]:
        rows = self.query(f"""SELECT data_release_id, history_position_max, {ts("ready_at_utc")} FROM control.release
                              WHERE ready_at_utc IS NOT NULL ORDER BY ready_at_utc, history_position_max""")
        return [{"data_release_id": r, "history_position_max": int(h), "ready_at_utc": t} for r, h, t in rows]

    # public releases ----------------------------------------------------------------------
    def stage_public(self, public_release_id: str, data_release_id: str, run_id: str, staged_at: str) -> None:
        if self.one("SELECT count(*) FROM control.public_release WHERE public_release_id = ?", [public_release_id]):
            return
        self.con.execute(
            "INSERT INTO control.public_release VALUES (?, ?, 'CANDIDATE', ?, CAST(? AS TIMESTAMPTZ), NULL, NULL)",
            [public_release_id, data_release_id, run_id, staged_at],
        )

    def activate_public(
        self, public_release_id: str, published_at: str, approval_id: str, previous_state: str = "SUPERSEDED"
    ) -> None:
        self.con.execute(
            "UPDATE control.public_release SET state = ? WHERE state = 'ACTIVE' AND public_release_id <> ?",
            [previous_state, public_release_id],
        )
        self.con.execute(
            "UPDATE control.public_release SET state = 'ACTIVE', published_at_utc = "
            "coalesce(published_at_utc, CAST(? AS TIMESTAMPTZ)), approval_id = ? WHERE public_release_id = ?",
            [published_at, approval_id, public_release_id],
        )

    def public_state(self, public_release_id: str) -> str | None:
        return self.one("SELECT state FROM control.public_release WHERE public_release_id = ?", [public_release_id])
