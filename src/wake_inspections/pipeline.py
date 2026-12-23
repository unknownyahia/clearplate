"""The ``run`` command: capture or read inputs, accept them, apply history, build and install a release (3-9)."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from . import CODE_REVISION
from .catalog import Catalog
from .errors import EXIT_INTEGRITY, EXIT_OK, EXIT_REJECTED, CommandError, usage
from .health import RUN_FLOOR_BYTES
from .history import derive_versions, visit_key
from .hooks import Hooks
from .manifest import InputManifest, Member, SnapshotSet, load_manifest
from .release import (
    finalize_manifest,
    history_digest,
    identity,
    install,
    recover,
    release_id_of,
    swap_private_pointer,
    write_ready,
)
from .sources import Outcome, check_member, dispositions, parse_rows
from .util import SOURCES, canonical, parse_utc, sha256_bytes, utc_text, write_bytes_atomic, write_json_atomic
from .warehouse import SourceInput, compute_reports, write_reports, write_tables
from .workspace import RunReceipt, Workspace, WriterLock, internal_failure

DEFAULT_MANIFEST = Path("tests/fixtures/demo/input_manifest.json")
PROFILES = ("fixture", "replay", "live")


def config_digest(manifest: InputManifest | None) -> str:
    config = {"code_revision": CODE_REVISION, "limits": {"member_bytes": 512 << 20, "set_bytes": 1 << 30}}
    if manifest is not None:
        config.update({"key_modes": manifest.key_modes, "policy_versions": manifest.policy_versions})
    return sha256_bytes(canonical(config))


def default_manifest() -> Path:
    if DEFAULT_MANIFEST.is_file():
        return DEFAULT_MANIFEST
    repo_copy = Path(__file__).resolve().parents[2] / DEFAULT_MANIFEST
    return repo_copy if repo_copy.is_file() else DEFAULT_MANIFEST


@dataclass
class AcceptedSet:
    snapshot_set: SnapshotSet
    inputs: dict[str, SourceInput]
    rows: dict[str, list[dict]]


def accept_set(
    ws: Workspace,
    catalog: Catalog,
    receipt: RunReceipt,
    number: int,
    total: int,
    snapshot_set: SnapshotSet,
    order: list[str],
    key_modes: dict,
    clock: str,
) -> tuple[AcceptedSet | None, str | None]:
    """Check each member, keep accepted bytes in the raw store and rejected bytes under the receipt."""
    set_bytes = 0
    payloads: dict[str, bytes | None] = {}
    for source in order:
        member = snapshot_set.members[source]
        payloads[source] = member.path.read_bytes() if member.path.is_file() else None
        set_bytes += len(payloads[source] or b"")
    scratch = ws.staging(receipt.run_id) / "load"
    first_reason = None
    inputs: dict[str, SourceInput] = {}
    parsed: dict[str, list[dict]] = {}
    receipt_folder = receipt.folder / "sources" if total == 1 else receipt.folder / "sources" / f"set-{number:03d}"
    for source in order:
        member: Member = snapshot_set.members[source]
        payload = payloads[source]
        outcome: Outcome = check_member(payload, member, set_bytes, scratch)
        new = not catalog.snapshot_known(member.snapshot_id)
        raw_rel = None
        if outcome.accepted:
            raw = ws.raw_path(member.payload_sha256)
            if not raw.exists():
                write_bytes_atomic(raw, payload)
            raw_rel = ws.relative(raw)
            if new:
                catalog.record_snapshot(
                    member, outcome.completeness_level, outcome.parsed_rows, receipt.run_id, raw_rel
                )
                receipt["new_observations"] += 1
            if outcome.completeness_level == "STRUCTURAL_ONLY":
                receipt.warn("STRUCTURAL_ONLY_INPUT")
            rows = parse_rows(source, outcome)
            parsed[source] = rows
            inputs[source] = SourceInput(
                source,
                member.snapshot_id,
                member.received_at_utc,
                outcome.completeness_level,
                key_modes[source],
                rows,
                dispositions(source, rows),
            )
        else:
            first_reason = first_reason or outcome.reason_code
            if payload is not None:
                write_bytes_atomic(receipt.folder / "rejected" / f"{source}.csv", payload)
        write_json_atomic(
            receipt_folder / f"{source}.json",
            {
                "schema_version": 1,
                "run_id": receipt.run_id,
                "source": source,
                "attempt": number,
                "status": "ACCEPTED" if outcome.accepted else "REJECTED",
                "reason_code": outcome.reason_code,
                "snapshot_id": member.snapshot_id,
                "pull_id": member.pull_id,
                "payload_sha256": member.payload_sha256,
                "bytes": member.bytes,
                "parsed_rows": outcome.parsed_rows,
                "loaded_rows": outcome.loaded_rows,
                "count_before": member.count_before,
                "count_after": member.count_after,
                "completeness_level": outcome.completeness_level,
                "received_at_utc": member.received_at_utc,
                "accepted_at_utc": clock if outcome.accepted else None,
                "raw_path": raw_rel,
                "new_observation": new,
            },
        )
    shutil.rmtree(scratch, ignore_errors=True)
    if first_reason:
        return None, first_reason
    if any(row["score_status"] == "SCORED" and row["score"] == 0 for row in parsed["inspections"]):
        receipt.warn("ZERO_SCORE")
    return AcceptedSet(snapshot_set, inputs, parsed), None


def apply_history(catalog: Catalog, receipt: RunReceipt, accepted: AcceptedSet, key_modes: dict, clock: str) -> None:
    """One control.history_apply row per new snapshot set; re-applying an applied set adds nothing."""
    snapshot_set = accepted.snapshot_set
    if catalog.applied_position(snapshot_set.snapshot_set_id) is not None:
        return
    position = catalog.history_position_max() + 1
    member = snapshot_set.members["inspections"]
    versions = derive_versions(
        catalog.latest_versions(),
        accepted.rows["inspections"],
        key_modes["inspections"],
        member.snapshot_id,
        member.received_at_utc,
        position,
        accepted.inputs["inspections"].completeness_level == "CORROBORATED",
    )
    catalog.con.execute("BEGIN TRANSACTION")
    try:
        catalog.insert_versions(versions)
        catalog.add_apply(
            position,
            snapshot_set.snapshot_set_id,
            snapshot_set.content_set_digest,
            member.snapshot_id,
            key_modes["inspections"],
            len(versions),
            receipt.run_id,
            clock,
        )
        catalog.con.execute("COMMIT")
    except Exception:
        catalog.con.execute("ROLLBACK")
        raise


def materialize_inspections(catalog: Catalog, accepted: AcceptedSet, key_mode: str) -> None:
    """silver.inspection holds only the latest accepted inspections snapshot."""
    source = accepted.inputs["inspections"]
    disposition = {record["ordinal"]: record["disposition"] for record in source.dispositions.records}
    catalog.replace_silver_inspection(
        [
            {
                "snapshot_id": source.snapshot_id,
                "source_row_ordinal": row["ordinal"],
                "visit_key": visit_key(key_mode, row, source.snapshot_id),
                "record_id": row["record_id"],
                "facility_id": row["facility_id"],
                "event_date": row["event_date"],
                "visit_type_raw": row["visit_type_raw"],
                "visit_type": row["visit_type"],
                "score": str(row["score"]) if row["score"] is not None else None,
                "score_status": row["score_status"],
                "disposition": disposition.get(row["ordinal"]),
            }
            for row in accepted.rows["inspections"]
        ]
    )


def build_release(
    ws: Workspace,
    catalog: Catalog,
    receipt: RunReceipt,
    manifest: InputManifest,
    accepted: AcceptedSet,
    hooks: Hooks,
    clock: str,
) -> str:
    position_max = catalog.history_position_max()
    ident = identity(
        CODE_REVISION,
        accepted.snapshot_set.content_set_digest,
        history_digest(catalog.applies(position_max)),
        position_max,
        manifest.policy_versions,
    )
    release_id = release_id_of(ident)
    staging = ws.staging(receipt.run_id) / "release"
    if staging.exists():
        shutil.rmtree(staging)
    ambiguous = {
        row[0]
        for row in catalog.query(
            "SELECT visit_key FROM silver.visit_version WHERE state = 'AMBIGUOUS' AND history_position <= ?",
            [position_max],
        )
    }
    write_tables(staging / "tables", accepted.inputs, ambiguous)
    history_path = staging / "history" / "visit_version.parquet"
    history_path.parent.mkdir(parents=True, exist_ok=True)
    catalog.con.execute(
        f"COPY (SELECT * FROM silver.visit_version WHERE history_position <= {int(position_max)} "
        f"ORDER BY visit_key, version_seq) TO '{history_path}' (FORMAT parquet)"
    )
    write_reports(staging / "reports", compute_reports(accepted.inputs))
    current = ws.current_release_id()
    finalize_manifest(
        staging,
        {
            **ident,
            "data_release_id": release_id,
            "parent_release_id": current,
            "built_by_run_id": receipt.run_id,
            "data_class": manifest.data_class,
            "key_modes": manifest.key_modes,
            "warnings": sorted(receipt["warnings"]),
            "inputs": [
                {
                    "source": source,
                    "snapshot_id": member.snapshot_id,
                    "payload_sha256": member.payload_sha256,
                    "bytes": member.bytes,
                    "received_at_utc": member.received_at_utc,
                    "corroboration_method": member.method,
                    "count_before": member.count_before,
                    "count_after": member.count_after,
                    "completeness_level": accepted.inputs[source].completeness_level,
                    "raw_path": ws.relative(ws.raw_path(member.payload_sha256)),
                }
                for source, member in ((s, accepted.snapshot_set.members[s]) for s in SOURCES)
            ],
        },
    )
    hooks.fire("after_stage")
    install(ws, catalog, receipt, staging, {"data_release_id": release_id})
    hooks.fire("after_install")
    swap_private_pointer(ws, release_id, receipt.run_id, clock)
    hooks.fire("after_private_pointer")
    write_ready(ws, catalog, release_id, receipt.run_id, clock, repaired=False)
    return release_id


def run_command(workspace: str, profile: str, input_manifest: str | None) -> int:
    hooks = Hooks.from_env()
    if profile not in PROFILES:
        raise usage(f"unknown profile {profile!r}; use fixture, replay or live")
    ws = Workspace.open(workspace)
    manifest: InputManifest | None = None
    if profile == "live":
        if input_manifest:
            raise usage("run --profile live captures its own inputs; --input-manifest is not allowed")
    else:
        if profile == "replay" and not input_manifest:
            raise usage("run --profile replay needs --input-manifest")
        manifest = load_manifest(Path(input_manifest) if input_manifest else default_manifest())
        if profile == "fixture" and manifest.data_class != "synthetic":
            raise usage("the fixture profile only accepts synthetic inputs; use replay for other data")
    default_clock = parse_utc(manifest.latest_received) if (profile == "fixture" and manifest) else None
    started = hooks.now(default_clock)
    clock = utc_text(started)
    ws.private.mkdir(parents=True, exist_ok=True)
    receipt = RunReceipt(
        ws, "run", profile, hooks, started, manifest.sha256 if manifest else None, config_digest(manifest)
    )
    lock = WriterLock(ws)
    if not lock.acquire():
        raise receipt.skipped_busy()
    catalog = None
    try:
        catalog = Catalog(ws.catalog_path, ws.staging(receipt.run_id) / "tmp")
        receipt["run_seq"] = catalog.register_run(receipt.run_id, "run", profile, clock)
        receipt.write()
        hooks.hold_lock()
        receipt["recovered_runs"] = recover(ws, catalog, receipt, clock)
        receipt["private_pointer_before"] = receipt["private_pointer_after"] = ws.current_release_id()
        receipt["public_pointer_before"] = receipt["public_pointer_after"] = ws.current_public_id()
        receipt["history_position_max"] = catalog.history_position_max()
        free = hooks.free_bytes(ws.root)
        if free < RUN_FLOOR_BYTES:  # stop before the disk is full, not halfway through a capture (P-020)
            raise CommandError(
                EXIT_INTEGRITY,
                "RESOURCE_LIMIT",
                f"the disk that holds the workspace has {free / 1e9:.1f} GB free; a run needs "
                f"{RUN_FLOOR_BYTES / 1e9:g} GB",
            )
        if profile == "live":
            from .live import capture, write_replay_manifest

            manifest = capture(ws, receipt, hooks, clock)
            receipt["config_digest"] = config_digest(manifest)
            try:
                return process(ws, catalog, receipt, manifest, profile, hooks, clock)
            finally:
                write_replay_manifest(ws, receipt, manifest)
        return process(ws, catalog, receipt, manifest, profile, hooks, clock)
    except CommandError as error:
        status = "REJECTED" if error.exit_code == EXIT_REJECTED else "FAILED"
        receipt.finish(status, error.exit_code, error.reason_code)
        _record_failed_attempt(ws, catalog, clock)
        raise
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        failure = internal_failure(receipt, error)
        _record_failed_attempt(ws, catalog, clock)
        raise failure from error
    finally:
        if catalog is not None:
            catalog.close()
        shutil.rmtree(ws.staging(receipt.run_id), ignore_errors=True)
        lock.release()


def _record_failed_attempt(ws: Workspace, catalog: Catalog | None, clock: str) -> None:
    """public/status.json records the failed attempt; a second failure here must not hide the first."""
    if catalog is None:
        return
    from .public import update_status

    try:
        update_status(ws, catalog, clock, attempt_ok=False)
    except Exception as error:  # noqa: BLE001
        print(f"wake-inspections: could not update public/status.json: {error}", file=sys.stderr)


def process(
    ws: Workspace,
    catalog: Catalog,
    receipt: RunReceipt,
    manifest: InputManifest,
    profile: str,
    hooks: Hooks,
    clock: str,
) -> int:
    from .public import stage_and_maybe_publish, update_status

    last: AcceptedSet | None = None
    total = len(manifest.snapshot_sets)
    for number, (snapshot_set, order) in enumerate(zip(manifest.snapshot_sets, manifest.member_order, strict=True), 1):
        accepted, reason = accept_set(
            ws, catalog, receipt, number, total, snapshot_set, order, manifest.key_modes, clock
        )
        if accepted is None:
            receipt["snapshot_ids"] = []
            raise CommandError(EXIT_REJECTED, reason, f"snapshot set {number} rejected: {reason}")
        apply_history(catalog, receipt, accepted, manifest.key_modes, clock)
        last = accepted
        receipt["snapshot_ids"] = [snapshot_set.members[source].snapshot_id for source in order]
    assert last is not None
    receipt["content_set_digest"] = last.snapshot_set.content_set_digest
    receipt["history_position_max"] = catalog.history_position_max()
    materialize_inspections(catalog, last, manifest.key_modes["inspections"])

    current_id = ws.current_release_id()
    current = catalog.release(current_id) if current_id else None
    if (
        current is not None
        and current["content_set_digest"] == receipt["content_set_digest"]
        and not catalog.versions_above(int(current["history_position_max"]))
    ):
        receipt["data_release_id"] = current_id
        # the private release is unchanged, but study summaries may have moved since the last candidate
        published = stage_and_maybe_publish(ws, catalog, receipt, current_id, profile, clock)
        if published:
            receipt["public_pointer_after"] = published
        update_status(ws, catalog, clock, attempt_ok=True)
        return receipt.finish("NO_CHANGE", EXIT_OK)

    release_id = build_release(ws, catalog, receipt, manifest, last, hooks, clock)
    receipt["data_release_id"] = release_id
    receipt["private_pointer_after"] = release_id
    published = stage_and_maybe_publish(ws, catalog, receipt, release_id, profile, clock)
    if published:
        receipt["public_pointer_after"] = published
    update_status(ws, catalog, clock, attempt_ok=True)
    return receipt.finish("COMPLETED", EXIT_OK)
