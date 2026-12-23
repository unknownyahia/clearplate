"""research register | features | score | label | evaluate | approve-model (CONTRACTS sections 3, 10, 11)."""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from ..approvals import archive_approval, check_approval, load_approval
from ..catalog import Catalog
from ..cycle import upcoming_origin
from ..errors import EXIT_INTEGRITY, EXIT_REJECTED, CommandError, usage
from ..health import GATE_B_WEEKLY_CAPTURES, live_capture_starts, run_receipts, weekly_run
from ..hooks import Hooks
from ..util import (
    canonical,
    connect,
    parse_utc,
    read_csv_dicts,
    read_json,
    read_parquet_dicts,
    round6,
    sha256_bytes,
    sha256_file,
    sql_quote,
    utc_text,
    write_json_atomic,
    write_parquet,
)
from ..workspace import RunReceipt, Workspace, WriterLock, internal_failure
from .data import (
    as_of_versions,
    corroborated_captures,
    event_order_versions,
    evidence_records,
    label_versions_event_order,
    label_versions_observed,
    pin_time,
    pinned_position,
)
from .evaluation import evaluate
from .features import FEATURE_COLUMNS, FEATURE_TYPES, OriginInputs, availability_problems, compute_origin
from .labels import adjudicate, material_gap
from .models import Model
from .protocol import Protocol, load_protocol, parse_origin

ADJUDICATION_RULE_VERSION = "label-rules-1"


class Session:
    """A research command holding the writer lock, with its receipt and catalog."""

    def __init__(self, workspace: str, command: str) -> None:
        self.hooks = Hooks.from_env()
        self.ws = Workspace.open(workspace, must_exist=True)
        self.clock = self.hooks.now()
        self.receipt = RunReceipt(self.ws, command, None, self.hooks, self.clock)
        self.lock = WriterLock(self.ws)
        if not self.lock.acquire():
            raise self.receipt.skipped_busy()
        self.catalog = Catalog(self.ws.catalog_path, self.ws.staging(self.receipt.run_id) / "tmp")
        self.receipt["run_seq"] = self.catalog.register_run(self.receipt.run_id, command, None, utc_text(self.clock))
        self.receipt["private_pointer_before"] = self.receipt["private_pointer_after"] = self.ws.current_release_id()
        self.receipt["public_pointer_before"] = self.receipt["public_pointer_after"] = self.ws.current_public_id()
        self.receipt["history_position_max"] = self.catalog.history_position_max()
        self.receipt.write()

    @property
    def now(self) -> str:
        return utc_text(self.clock)

    def close(self) -> None:
        self.catalog.close()
        shutil.rmtree(self.ws.staging(self.receipt.run_id), ignore_errors=True)
        self.lock.release()


def run_session(workspace: str, command: str, body) -> int:
    session = Session(workspace, command)
    try:
        code = body(session)
        return session.receipt.finish("COMPLETED", code) if code == 0 else code
    except CommandError as error:
        status = "REJECTED" if error.exit_code == EXIT_REJECTED else "FAILED"
        session.receipt.finish(status, error.exit_code, error.reason_code)
        raise
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        raise internal_failure(session.receipt, error) from error
    finally:
        session.close()


def protocol_dir(ws: Workspace, protocol: Protocol) -> Path:
    return ws.research / protocol.protocol_id


def registration(ws: Workspace, protocol: Protocol) -> dict | None:
    path = protocol_dir(ws, protocol) / "registration.json"
    if not path.is_file():
        return None
    info = read_json(path)
    if info["protocol_sha256"] != protocol.sha256:
        raise usage(f"{protocol.protocol_id} is registered with a different protocol file", "PROTOCOL_MISMATCH")
    return info


def origin_dir(ws: Workspace, protocol: Protocol, origin: date) -> Path:
    return protocol_dir(ws, protocol) / "origins" / origin.isoformat()


# ----------------------------------------------------------------------------- models and registry


def model_dir(ws: Workspace, version: str) -> Path:
    if not version or "/" in version or version.startswith("."):
        raise usage(f"not a model version: {version!r}")
    return ws.models / version


def save_model(ws: Workspace, model: Model, role: str, evaluation_id: str, at: str) -> str:
    folder = model_dir(ws, model.version)
    if not (folder / "model.json").is_file():
        write_json_atomic(folder / "model.json", model.spec)
        write_json_atomic(
            folder / "registry.json",
            [
                {
                    "at_utc": at,
                    "by": "research evaluate",
                    "evidence": {"evaluation_id": evaluation_id},
                    "reason": f"fitted as the development {role}",
                    "scope": ["development"],
                    "state": "experimental",
                }
            ],
        )
    return model.version


def load_model(ws: Workspace, version: str) -> tuple[Model, list[dict]]:
    folder = model_dir(ws, version)
    if not (folder / "model.json").is_file():
        raise usage(f"model {version} does not exist", "MODEL_UNKNOWN")
    return Model(read_json(folder / "model.json")), read_json(folder / "registry.json")


def approve_model(session: Session, version: str, approval_path: str) -> int:
    approval, digest = load_approval(approval_path)
    archive_approval(session.receipt.folder, approval_path, digest)
    check_approval(approval, "model", version, check_previous=False)
    _, registry = load_model(session.ws, version)
    if any(entry.get("evidence", {}).get("approval_id") == approval["approval_id"] for entry in registry):
        print(f"approve-model: {approval['approval_id']} is already recorded for {version}")
        return 0
    registry.append(
        {
            "at_utc": session.now,
            "by": approval["approver"],
            "evidence": {"approval_id": approval["approval_id"], "approval_sha256": digest},
            "reason": "approval file",
            "scope": list(approval["scope"]),
            "state": "validated",
        }
    )
    write_json_atomic(model_dir(session.ws, version) / "registry.json", registry)
    print(f"approve-model: {version} now {', '.join(approval['scope'])}")
    return 0


def shadow_approved(registry: list[dict]) -> bool:
    return any(
        "shadow_scoring" in entry.get("scope", []) and entry.get("state") in ("validated", "experimental")
        for entry in registry
    ) and registry[-1].get("state") not in ("rejected", "retired")


# ----------------------------------------------------------------------------- register


def registration_checks(session: Session, protocol: Protocol, evidence: dict) -> dict:
    """What must hold before a study is frozen, checked here rather than by a person (docs/problems/P-017).

    The first origin (``prospective_from``) is the next origin and its scoring window has not opened. A workspace
    with live captures has the consecutive weekly captures that Gate B asks for, and an ``observed_as_of``
    protocol has the visit history its features read, which exists only once Step 5 has promoted the key.
    Both models are named and approved for shadow scoring, since a registration cannot be changed later.
    A workspace without live captures (fixture or replay) only rehearses the study. Returns what was found.
    """
    if not evidence.get("prospective_from"):
        raise usage("the approval's evidence names no prospective_from, the study's first origin", "NO_FIRST_ORIGIN")
    first = parse_origin(protocol, str(evidence["prospective_from"]))
    now = session.clock
    upcoming = upcoming_origin(now, protocol)
    opens, closes = protocol.scoring_window(upcoming)
    if now >= opens:
        raise CommandError(
            EXIT_REJECTED,
            "SCORING_WINDOW_OPEN",
            f"the scoring window for {upcoming} is open until {utc_text(closes)}; register after it closes",
        )
    if first != upcoming:
        raise CommandError(
            EXIT_REJECTED,
            "FIRST_ORIGIN_NOT_NEXT",
            f"prospective_from is {first}, but the next origin is {upcoming}: register for it before {utc_text(opens)}",
        )
    starts = live_capture_starts(run_receipts(session.ws.root))
    weekly = len(weekly_run(starts))
    if starts and weekly < GATE_B_WEEKLY_CAPTURES:
        raise CommandError(
            EXIT_REJECTED,
            "TOO_FEW_WEEKLY_CAPTURES",
            f"{weekly} of the {GATE_B_WEEKLY_CAPTURES} consecutive weekly live captures that Gate B needs before "
            "the study is registered (playbook Step 2)",
        )
    history = None
    if protocol.evidence_mode == "observed_as_of":
        history = session.catalog.con.execute("SELECT count(*) FROM admissible_visit_versions").fetchone()[0]
        if not history:
            raise CommandError(
                EXIT_REJECTED,
                "NO_VISIT_HISTORY",
                "there is no visit history to forecast from: Step 5 must promote the inspections key mode and a "
                "capture must build the history before the study is registered (CONTRACTS section 7)",
            )
    for role in ("candidate", "baseline"):
        version = evidence.get(f"{role}_model_version")
        if not version:
            raise usage(f"the approval's evidence names no {role}_model_version", "NO_REGISTERED_MODELS")
        _, registry = load_model(session.ws, version)
        if not shadow_approved(registry):
            raise CommandError(EXIT_INTEGRITY, "MODEL_NOT_APPROVED", f"{version} has no shadow_scoring approval")
    return {"prospective_from": first.isoformat(), "weekly_live_captures": weekly, "visit_history_rows": history}


def register(session: Session, protocol_path: str, approval_path: str) -> int:
    protocol = load_protocol(protocol_path)
    approval, digest = load_approval(approval_path)
    archive_approval(session.receipt.folder, approval_path, digest)
    check_approval(approval, "protocol", protocol.protocol_id, check_previous=False)
    folder = protocol_dir(session.ws, protocol)
    existing = folder / "registration.json"
    if existing.is_file():
        if read_json(existing)["protocol_sha256"] == protocol.sha256:
            print(f"register: {protocol.protocol_id} is already registered with this file")
            return 0
        raise CommandError(
            EXIT_INTEGRITY,
            "PROTOCOL_ALREADY_REGISTERED",
            f"{protocol.protocol_id} is registered with a different protocol file",
        )
    evidence = approval.get("evidence") or {}
    found = registration_checks(session, protocol, evidence)
    models = {role: evidence[f"{role}_model_version"] for role in ("candidate", "baseline")}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "protocol.toml").write_text(protocol.text, encoding="utf-8")
    write_json_atomic(
        existing,
        {
            "approval_id": approval["approval_id"],
            "approval_sha256": digest,
            "baseline_model_version": models["baseline"],
            "candidate_model_version": models["candidate"],
            "protocol_id": protocol.protocol_id,
            "protocol_sha256": protocol.sha256,
            "registered_at_utc": session.now,
            "schema_version": 1,
            **found,
        },
    )
    print(f"register: {protocol.protocol_id} frozen ({protocol.sha256[:12]})")
    return 0


# ----------------------------------------------------------------------------- features


def release_inventory(ws: Workspace, release_id: str | None) -> dict[str, str]:
    if not release_id or not (ws.release_dir(release_id) / "tables" / "facility_inventory.parquet").is_file():
        return {}
    return {
        row["facility_id"]: row["facility_type"] or "UNSPECIFIED"
        for row in read_parquet_dicts(ws.release_dir(release_id) / "tables" / "facility_inventory.parquet")
    }


def build_features(session: Session, protocol: Protocol, origin: date, view_time: datetime) -> dict:
    """Write eligibility, features, provenance and pin for one origin (replacing an unsealed earlier set)."""
    ws, con = session.ws, session.catalog.con
    if protocol.evidence_mode == "observed_as_of":
        release_id, position = pinned_position(con, utc_text(view_time))
        history = con.execute(
            "SELECT count(*) FROM admissible_visit_versions WHERE history_position <= ?", [position]
        ).fetchone()[0]
        if not history:
            raise CommandError(
                EXIT_REJECTED,
                "NO_VISIT_HISTORY",
                "observed_as_of needs visit history, and the pinned release has none: inspections are still in "
                "snapshot_local key mode until Step 5 promotes them (CONTRACTS section 7)",
            )
        versions = as_of_versions(con, origin, position)
    else:  # the event-order view reads the current release's latest snapshot, with an assumed lag
        release_id, position = session.ws.current_release_id(), 0
        versions = event_order_versions(con, origin, view_time, protocol.assumed_lag_days)
    records = [r for r in evidence_records(protocol_dir(ws, protocol)) if parse_utc(r["recorded_at_utc"]) < view_time]
    exits = {
        r["facility_id"]: date.fromisoformat(r["exit_date"])
        for r in records
        if r["assertion"] == "CONFIRMED_EXIT" and r.get("facility_id") and r.get("exit_date")
    }
    inputs = OriginInputs(origin, versions, release_inventory(ws, release_id), exits, view_time)
    eligibility, features, provenance = compute_origin(protocol, inputs)
    problems = availability_problems(features, provenance, origin, view_time)
    if problems:
        raise CommandError(EXIT_INTEGRITY, "FEATURE_AVAILABILITY_FAILED", "; ".join(problems[:3]))
    folder = origin_dir(ws, protocol, origin)
    work = folder.parent / f".build-{uuid.uuid4().hex}"
    common = {"origin_date": origin.isoformat()}
    write_parquet(
        work / "eligibility.parquet",
        {
            "origin_date": "DATE",
            "facility_id": "VARCHAR",
            "protocol_id": "VARCHAR",
            "cohort": "VARCHAR",
            "eligible": "BOOLEAN",
            "eligibility_reason": "VARCHAR",
            "input_release_id": "VARCHAR",
            "pinned_history_position": "BIGINT",
            "evidence_mode": "VARCHAR",
            "scoring_started_at_utc": "TIMESTAMPTZ",
        },
        (
            {
                **common,
                **row,
                "protocol_id": protocol.protocol_id,
                "input_release_id": release_id,
                "pinned_history_position": position,
                "evidence_mode": protocol.evidence_mode,
                "scoring_started_at_utc": utc_text(view_time),
            }
            for row in eligibility
        ),
    )
    write_parquet(
        work / "features.parquet",
        {
            "origin_date": "DATE",
            "facility_id": "VARCHAR",
            "feature_spec": "VARCHAR",
            **FEATURE_TYPES,
            "earliest_contributing_date": "DATE",
            "latest_contributing_date": "DATE",
            "latest_contributing_ready_at_utc": "TIMESTAMPTZ",
        },
        ({**common, **row, "feature_spec": protocol.feature_spec} for row in features),
    )
    write_parquet(
        work / "feature_provenance.parquet",
        {
            "origin_date": "DATE",
            "facility_id": "VARCHAR",
            "visit_key": "VARCHAR",
            "version_seq": "INTEGER",
            "history_position": "BIGINT",
            "ready_at_utc": "TIMESTAMPTZ",
            "feature_family": "VARCHAR",
        },
        ({**common, **row} for row in provenance),
    )
    pin = {
        "evidence_mode": protocol.evidence_mode,
        "input_release_id": release_id,
        "origin_date": origin.isoformat(),
        "pinned_history_position": position,
        "protocol_id": protocol.protocol_id,
        "scoring_started_at_utc": utc_text(view_time),
        "schema_version": 1,
    }
    write_json_atomic(work / "pin.json", pin)
    if folder.exists():
        for name in (
            "eligibility.parquet",
            "features.parquet",
            "feature_provenance.parquet",
            "pin.json",
            "predictions.parquet",
        ):
            (folder / name).unlink(missing_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    for path in work.iterdir():
        path.rename(folder / path.name)
    work.rmdir()
    counts = {"universe": len(eligibility), "eligible": sum(r["eligible"] for r in eligibility)}
    for reason in sorted({r["eligibility_reason"] for r in eligibility}):
        counts[reason] = sum(r["eligibility_reason"] == reason for r in eligibility)
    return {**pin, "counts": counts}


def features_command(session: Session, protocol_path: str, origin_text: str) -> int:
    protocol = load_protocol(protocol_path)
    registration(session.ws, protocol)
    origin = parse_origin(protocol, origin_text)
    folder = origin_dir(session.ws, protocol, origin)
    if (folder / "score_receipt.json").is_file():
        print(f"features: {origin} is sealed; its feature files are unchanged")
        return 0
    summary = build_features(session, protocol, origin, pin_time(protocol, origin, session.clock))
    session.receipt["data_release_id"] = summary["input_release_id"]
    print(
        f"features: {origin} pinned to {summary['input_release_id']} (position {summary['pinned_history_position']}); "
        f"{summary['counts']}"
    )
    return 0


# ----------------------------------------------------------------------------- score


def score_command(session: Session, protocol_path: str, origin_text: str) -> int:
    ws = session.ws
    protocol = load_protocol(protocol_path)
    info = registration(ws, protocol)
    if info is None:
        raise usage(f"{protocol.protocol_id} is not registered; run research register first", "NOT_REGISTERED")
    if not info.get("candidate_model_version") or not info.get("baseline_model_version"):
        raise usage("the registration names no candidate and baseline model", "NO_REGISTERED_MODELS")
    origin = parse_origin(protocol, origin_text)
    folder = origin_dir(ws, protocol, origin)
    pair = {"baseline": info["baseline_model_version"], "candidate": info["candidate_model_version"]}
    receipt_path = folder / "score_receipt.json"
    if receipt_path.is_file():
        sealed = read_json(receipt_path)
        if {role: item["model_version"] for role, item in sealed["models"].items()} == pair:
            print(f"score: {origin} is already sealed; existing receipt {receipt_path}")
            session.receipt["data_release_id"] = read_json(folder / "pin.json").get("input_release_id")
            return 0
        raise CommandError(EXIT_INTEGRITY, "ORIGIN_SEALED_WITH_OTHER_MODELS", f"{origin} was sealed with other models")
    start, end = protocol.scoring_window(origin)
    if session.clock < start:
        raise CommandError(EXIT_REJECTED, "SCORING_WINDOW_NOT_OPEN", f"scoring for {origin} opens at {utc_text(start)}")
    if session.clock >= end:
        raise CommandError(EXIT_REJECTED, "SCORING_WINDOW_CLOSED", f"scoring for {origin} closed at {utc_text(end)}")
    models = {}
    for role, version in pair.items():
        model, registry = load_model(ws, version)
        if not shadow_approved(registry):
            raise CommandError(EXIT_INTEGRITY, "MODEL_NOT_APPROVED", f"{version} has no shadow_scoring approval")
        models[role] = model
    (folder / "predictions.parquet").unlink(missing_ok=True)  # discard an unsealed partial batch
    summary = build_features(session, protocol, origin, session.clock)
    eligible = {row["facility_id"] for row in read_parquet_dicts(folder / "eligibility.parquet") if row["eligible"]}
    features = [
        row for row in read_parquet_dicts(folder / "features.parquet", "facility_id") if row["facility_id"] in eligible
    ]
    feature_sha = sha256_file(folder / "features.parquet")
    rows = []
    for role, model in models.items():
        probabilities = model.predict(features) if features else np.zeros(0)
        for row, probability in zip(features, probabilities, strict=True):
            rows.append(
                {
                    "origin_date": origin.isoformat(),
                    "facility_id": row["facility_id"],
                    "model_version": model.version,
                    "protocol_id": protocol.protocol_id,
                    "model_role": role.upper(),
                    "probability": round6(float(probability)),
                    "scored_at_utc": session.now,
                    "feature_set_sha256": feature_sha,
                    "model_artifact_sha256": model.artifact_sha256,
                    "input_release_id": summary["input_release_id"],
                    "score_status": "SCORED" if np.isfinite(probability) else "MISSING_FEATURES",
                }
            )
    write_parquet(
        folder / "predictions.parquet",
        {
            "origin_date": "DATE",
            "facility_id": "VARCHAR",
            "model_version": "VARCHAR",
            "protocol_id": "VARCHAR",
            "model_role": "VARCHAR",
            "probability": "DOUBLE",
            "scored_at_utc": "TIMESTAMPTZ",
            "feature_set_sha256": "VARCHAR",
            "model_artifact_sha256": "VARCHAR",
            "input_release_id": "VARCHAR",
            "score_status": "VARCHAR",
        },
        sorted(rows, key=lambda r: (r["facility_id"], r["model_role"])),
    )
    if session.hooks.clock is None and datetime.now(UTC) >= end:
        (folder / "predictions.parquet").unlink(missing_ok=True)
        raise CommandError(EXIT_REJECTED, "SCORING_WINDOW_CLOSED", "the window closed before the batch was sealed")
    write_json_atomic(
        receipt_path,
        {
            "eligible_rows": len(features),
            "models": {
                role: {"model_artifact_sha256": model.artifact_sha256, "model_version": model.version}
                for role, model in models.items()
            },
            "predictions_sha256": sha256_file(folder / "predictions.parquet"),
            "protocol_id": protocol.protocol_id,
            "scored_rows": sum(r["score_status"] == "SCORED" for r in rows) // max(len(models), 1),
            "sealed_at_utc": session.now,
            "schema_version": 1,
        },
    )
    session.receipt["data_release_id"] = summary["input_release_id"]
    print(f"score: sealed {len(features)} eligible facilities for {origin} at {session.now}")
    return 0


# ----------------------------------------------------------------------------- label


def event_order_gap(ws: Workspace, protocol: Protocol, origin: date, cutoff: datetime) -> bool:
    """Development data has no weekly captures: a GAP month in the window, or a capture older than the
    cutoff, counts as a material gap."""
    release = ws.current_release_id()
    if release is None:
        return True
    manifest = read_json(ws.release_dir(release) / "manifest.json")
    received = max(parse_utc(item["received_at_utc"]) for item in manifest["inputs"] if item["source"] == "inspections")
    if received < cutoff:
        return True
    first_month, last_month = origin.isoformat()[:7], utc_text(cutoff)[:7]
    for row in read_csv_dicts(ws.release_dir(release) / "reports" / "coverage_month.csv"):
        if (
            row["source"] == "inspections"
            and row["status"] == "GAP"
            and first_month <= row["event_month"] <= last_month
        ):
            return True
    return False


def label_command(session: Session, protocol_path: str, origin_text: str) -> int:
    ws, con = session.ws, session.catalog.con
    protocol = load_protocol(protocol_path)
    registration(ws, protocol)
    origin = parse_origin(protocol, origin_text)
    cutoff = protocol.evidence_cutoff(origin)
    if session.clock < cutoff:
        raise CommandError(EXIT_REJECTED, "LABEL_NOT_MATURE", f"labels for {origin} mature at {utc_text(cutoff)}")
    folder = origin_dir(ws, protocol, origin)
    if not (folder / "eligibility.parquet").is_file():
        raise usage(f"no eligibility for {origin}; run research features or score first", "NO_ELIGIBILITY")
    eligible = sorted(
        row["facility_id"] for row in read_parquet_dicts(folder / "eligibility.parquet") if row["eligible"]
    )
    horizon_start, horizon_end = protocol.horizon(origin)
    if protocol.evidence_mode == "observed_as_of":
        versions = label_versions_observed(con, set(eligible))
        gap = material_gap(corroborated_captures(con), protocol.origin_utc(origin), cutoff, protocol.material_gap_days)
    else:
        versions = label_versions_event_order(con, set(eligible), protocol.assumed_lag_days)
        gap = event_order_gap(ws, protocol, origin, cutoff)
    evidence = evidence_records(protocol_dir(ws, protocol))
    by_facility: dict[str, dict[str, list[dict]]] = {}
    for key, items in versions.items():
        for facility in {v["facility_id"] for v in items}:
            by_facility.setdefault(facility, {})[key] = items
    rows = []
    for facility in eligible:
        outcome = adjudicate(
            facility,
            by_facility.get(facility, {}),
            evidence,
            horizon_start=horizon_start,
            horizon_end=horizon_end,
            cutoff=cutoff,
            coverage_gap=gap,
            routine_types=protocol.routine_types,
            threshold_below=protocol.threshold_below,
        )
        rows.append(
            {
                "protocol_id": protocol.protocol_id,
                "origin_date": origin.isoformat(),
                "facility_id": facility,
                "label_version": protocol.label_version,
                "status": outcome["status"],
                "label": outcome["label"],
                "target_visit_key": outcome["target_visit_key"],
                "target_event_date": outcome["target_event_date"],
                "target_score": outcome["target_score"],
                "horizon_start": horizon_start.isoformat(),
                "horizon_end": horizon_end.isoformat(),
                "evidence_cutoff_utc": utc_text(cutoff),
                "evidence_record_ids": ";".join(outcome["evidence_record_ids"]) or None,
                "adjudication_rule_version": ADJUDICATION_RULE_VERSION,
                "labelled_at_utc": session.now,
            }
        )
    write_parquet(
        folder / "labels.parquet",
        {
            "protocol_id": "VARCHAR",
            "origin_date": "DATE",
            "facility_id": "VARCHAR",
            "label_version": "VARCHAR",
            "status": "VARCHAR",
            "label": "INTEGER",
            "target_visit_key": "VARCHAR",
            "target_event_date": "DATE",
            "target_score": "DECIMAL(5,2)",
            "horizon_start": "DATE",
            "horizon_end": "DATE",
            "evidence_cutoff_utc": "TIMESTAMPTZ",
            "evidence_record_ids": "VARCHAR",
            "adjudication_rule_version": "VARCHAR",
            "labelled_at_utc": "TIMESTAMPTZ",
        },
        rows,
    )
    tally: dict[str, int] = {}
    for row in rows:
        tally[row["status"]] = tally.get(row["status"], 0) + 1
    print(f"label: {origin} at cutoff {utc_text(cutoff)}: {dict(sorted(tally.items()))}")
    return 0


# ----------------------------------------------------------------------------- evaluate


def development_rows(ws: Workspace, protocol: Protocol) -> list[dict]:
    rows = []
    con = connect()
    try:
        for folder in sorted((protocol_dir(ws, protocol) / "origins").glob("*")):
            labels, features = folder / "labels.parquet", folder / "features.parquet"
            if not (labels.is_file() and features.is_file()):
                continue
            query = f"""
                SELECT f.*, CAST(l.label AS INTEGER) AS y, l.target_visit_key,
                       strftime(l.evidence_cutoff_utc, '%Y-%m-%dT%H:%M:%SZ') AS evidence_cutoff_utc
                FROM read_parquet({sql_quote(str(features))}) f
                JOIN read_parquet({sql_quote(str(labels))}) l USING (facility_id)
                JOIN read_parquet({sql_quote(str(folder / "eligibility.parquet"))}) e USING (facility_id)
                WHERE e.eligible AND l.status = 'OBSERVED'
                ORDER BY f.facility_id"""
            cursor = con.execute(query)
            names = [item[0] for item in cursor.description]
            for values in cursor.fetchall():
                row = dict(zip(names, values, strict=True))
                row["origin_date"] = folder.name
                rows.append(
                    {
                        key: row[key]
                        for key in [
                            "facility_id",
                            "origin_date",
                            "y",
                            "target_visit_key",
                            "evidence_cutoff_utc",
                            *FEATURE_COLUMNS,
                        ]
                    }
                )
    finally:
        con.close()
    return rows


def evaluate_command(session: Session, protocol_path: str) -> int:
    ws = session.ws
    protocol = load_protocol(protocol_path)
    registration(ws, protocol)
    rows = development_rows(ws, protocol)
    result = evaluate(rows, protocol)
    digest = sha256_bytes(
        canonical(
            {
                "protocol": protocol.sha256,
                "rows": [[r["facility_id"], r["origin_date"], r["y"], r["target_visit_key"]] for r in rows],
            }
        )
    )
    evaluation_id = f"{session.now[:10]}-{digest[:12]}"
    folder = protocol_dir(ws, protocol) / "evaluations" / evaluation_id
    split_id = sha256_bytes(canonical(result["splits"]))[:12]
    write_json_atomic(
        protocol_dir(ws, protocol) / "splits" / f"{split_id}.json", {**result["splits"], "split_id": split_id}
    )
    if result["status"] != "EVALUATED":
        write_json_atomic(
            folder / "metrics.json",
            {
                **{k: v for k, v in result.items() if k != "splits"},
                "split_id": split_id,
                "evaluation_id": evaluation_id,
                "summary": {},
            },
        )
        raise CommandError(EXIT_REJECTED, "EVALUATION_INSUFFICIENT_DATA", result["message"])
    candidate = save_model(ws, result["final_candidate"], "candidate", evaluation_id, session.now)
    baseline = save_model(ws, result["final_baseline"], "baseline", evaluation_id, session.now)
    development = result["development"]
    metrics = {
        "evaluation_id": evaluation_id,
        "protocol_id": protocol.protocol_id,
        "protocol_sha256": protocol.sha256,
        "split_id": split_id,
        "status": result["status"],
        "selected_candidate": result["selected_candidate"],
        "selected_comparator": result["selected_comparator"],
        "development_losses": result["development_losses"],
        "development": development,
        "test": result.get("test"),
        "models": {"candidate": candidate, "baseline": baseline},
        "summary": {
            key: development.get(key)
            for key in (
                "brier_candidate",
                "brier_baseline",
                "brier_skill",
                "brier_skill_low",
                "brier_skill_high",
                "calibration_gap",
                "calibration_gap_low",
                "calibration_gap_high",
                "rows",
                "facilities",
                "unique_visits",
            )
        },
        "evaluated_at_utc": session.now,
    }
    write_json_atomic(folder / "metrics.json", metrics)
    write_parquet(
        folder / "rows.parquet",
        {
            "facility_id": "VARCHAR",
            "origin_date": "DATE",
            "target_visit_key": "VARCHAR",
            "y": "INTEGER",
            "p_candidate": "DOUBLE",
            "p_baseline": "DOUBLE",
        },
        (
            {
                "facility_id": r["facility_id"],
                "origin_date": r["origin_date"],
                "target_visit_key": r["target_visit_key"],
                "y": r["y"],
                "p_candidate": round6(c),
                "p_baseline": round6(b),
            }
            for r, c, b in zip(result["out_of_fold"], result["oof_candidate"], result["oof_baseline"], strict=True)
        ),
    )
    print(
        json.dumps(
            {"evaluation_id": evaluation_id, "candidate": candidate, "baseline": baseline, **metrics["summary"]},
            indent=2,
            sort_keys=True,
        )
    )
    return 0


# ----------------------------------------------------------------------------- dispatch


def dispatch(args) -> int:
    command = args.research_command
    if command == "register":
        return run_session(args.workspace, "research register", lambda s: register(s, args.protocol, args.approval))
    if command == "features":
        return run_session(
            args.workspace, "research features", lambda s: features_command(s, args.protocol, args.origin)
        )
    if command == "score":
        return run_session(args.workspace, "research score", lambda s: score_command(s, args.protocol, args.origin))
    if command == "label":
        return run_session(args.workspace, "research label", lambda s: label_command(s, args.protocol, args.origin))
    if command == "evaluate":
        return run_session(args.workspace, "research evaluate", lambda s: evaluate_command(s, args.protocol))
    if command == "approve-model":
        return run_session(
            args.workspace, "research approve-model", lambda s: approve_model(s, args.model, args.approval)
        )
    raise usage(f"unknown research command {command}")
