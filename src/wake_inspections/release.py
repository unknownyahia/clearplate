"""Private release identity, install with reuse or quarantine, pointer swap, readiness and recovery (section 8)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .catalog import Catalog
from .errors import EXIT_INTEGRITY, CommandError
from .util import (
    canonical,
    fsync_dir,
    fsync_tree,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json_atomic,
)
from .warehouse import REPORT_HEADERS
from .workspace import RunReceipt, Workspace, started_receipts

REQUIRED_FILES = [
    "tables/fact_inspection.parquet",
    "tables/fact_violation.parquet",
    "tables/dim_facility.parquet",
    "tables/facility_inventory.parquet",
    "tables/row_disposition.parquet",
    "history/visit_version.parquet",
] + [f"reports/{name}.csv" for name in REPORT_HEADERS]
IDENTITY_FIELDS = (
    "code_revision",
    "content_set_digest",
    "history_digest",
    "history_position_max",
    "policy_versions",
    "release_schema",
)


def history_digest(applies: list[tuple[int, str]]) -> str:
    return sha256_bytes(canonical([[position, set_id] for position, set_id in applies]))


def identity(code_revision: str, content: str, hist_digest: str, position_max: int, policy: dict) -> dict:
    return {
        "code_revision": code_revision,
        "content_set_digest": content,
        "history_digest": hist_digest,
        "history_position_max": position_max,
        "policy_versions": policy,
        "release_schema": 1,
    }


def release_id_of(identity_fields: dict) -> str:
    return sha256_bytes(canonical({key: identity_fields[key] for key in IDENTITY_FIELDS}))[:32]


def finalize_manifest(folder: Path, manifest: dict, skip: tuple[str, ...] = ("manifest.json", "ready.json")) -> dict:
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.relative_to(folder).as_posix() not in skip:
            files[path.relative_to(folder).as_posix()] = sha256_file(path)
    manifest = {**manifest, "files": files}
    write_json_atomic(folder / "manifest.json", manifest)
    return manifest


def verify_folder(folder: Path, expect_id: str | None = None, channel: str = "private") -> list[str]:
    """Re-hash every listed file and repeat the structural checks. Returns a list of problems (empty = valid)."""
    problems = []
    try:
        manifest = read_json(folder / "manifest.json")
    except (OSError, ValueError):
        return ["manifest.json missing or unreadable"]
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        return ["manifest lists no files"]
    for rel, digest in sorted(files.items()):
        path = folder / rel
        if ".." in Path(rel).parts or not path.is_file():
            problems.append(f"missing file {rel}")
        elif sha256_file(path) != digest:
            problems.append(f"digest mismatch {rel}")
    if channel == "private":
        own_id = manifest.get("data_release_id")
        for rel in REQUIRED_FILES:
            if rel not in files:
                problems.append(f"required file not listed: {rel}")
        if all(key in manifest for key in IDENTITY_FIELDS) and release_id_of(manifest) != own_id:
            problems.append("data_release_id does not match the identity fields")
    else:
        own_id = manifest.get("public_release_id")
        listed = {k: v for k, v in files.items()}
        recomputed = sha256_bytes(
            canonical(
                {
                    "data_release_id": manifest.get("data_release_id"),
                    "disclosure_policy": manifest.get("disclosure_policy"),
                    "files": listed,
                    "metric_versions": manifest.get("metric_versions"),
                }
            )
        )[:32]
        if recomputed != own_id:
            problems.append("public_release_id does not match the bundle contents")
    if expect_id and own_id != expect_id:
        problems.append(f"manifest names {own_id}, folder is {expect_id}")
    return problems


def install(ws: Workspace, catalog: Catalog, receipt: RunReceipt, staging: Path, manifest: dict) -> None:
    """Steps 2-3 of install: reuse or quarantine an existing folder, then rename staging into place and verify."""
    release_id = manifest["data_release_id"]
    target = ws.release_dir(release_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    reused = False
    if target.exists():
        try:
            built_by = read_json(target / "manifest.json").get("built_by_run_id")
        except (OSError, ValueError):
            built_by = None
        if not verify_folder(target, release_id):
            reused = True
            receipt["recovered_runs"].append({"action": "REUSED_INSTALLED_RELEASE", "run_id": built_by})
        else:
            failed = ws.failed_releases / f"{release_id}-{receipt.run_id}"
            failed.parent.mkdir(parents=True, exist_ok=True)
            os.rename(target, failed)
            fsync_dir(ws.releases)
            catalog.set_release_state(release_id, "FAILED")
            receipt["recovered_runs"].append({"action": "QUARANTINED_RELEASE", "run_id": built_by})
    if not reused:
        fsync_tree(staging)
        os.rename(staging, target)
        fsync_dir(ws.releases)
    shutil.rmtree(ws.staging(receipt.run_id), ignore_errors=True)
    problems = verify_folder(target, release_id)
    if problems:
        raise CommandError(EXIT_INTEGRITY, "RELEASE_VERIFY_FAILED", "; ".join(problems[:3]))
    installed = read_json(target / "manifest.json")
    if catalog.release(release_id) is None or catalog.release(release_id)["state"] == "FAILED":
        catalog.upsert_release(installed, receipt["started_at_utc"], "INSTALLED")


def swap_private_pointer(ws: Workspace, release_id: str, run_id: str, clock: str) -> None:
    previous = read_json(ws.private_pointer) if ws.private_pointer.is_file() else None
    write_json_atomic(
        ws.private_pointer,
        {
            "data_release_id": release_id,
            "generation": (previous["generation"] + 1) if previous else 1,
            "manifest_sha256": sha256_file(ws.release_dir(release_id) / "manifest.json"),
            "schema_version": 1,
            "updated_at_utc": clock,
            "updated_by_run_id": run_id,
        },
    )


def write_ready(ws: Workspace, catalog: Catalog, release_id: str, run_id: str, clock: str, repaired: bool) -> None:
    write_json_atomic(
        ws.release_dir(release_id) / "ready.json",
        {"data_release_id": release_id, "observed_by_run_id": run_id, "ready_at_utc": clock, "repaired": repaired},
    )
    catalog.set_ready(release_id, clock)


def recover(ws: Workspace, catalog: Catalog, receipt: RunReceipt, clock: str) -> list[dict]:
    """Run by every lock holder before its own work: discard crashed staging, complete a missing ready.json."""
    actions = []
    for other in started_receipts(ws, receipt.run_id):
        staging = ws.staging(other["run_id"])
        if staging.exists():
            shutil.rmtree(staging)
            actions.append({"action": "DISCARDED_STAGING", "run_id": other["run_id"]})
    if ws.private_pointer.is_file():
        pointer = read_json(ws.private_pointer)
        folder = ws.release_dir(pointer["data_release_id"])
        if folder.is_dir() and not (folder / "ready.json").is_file():
            if catalog.release(pointer["data_release_id"]) is None:
                catalog.upsert_release(read_json(folder / "manifest.json"), clock, "INSTALLED")
            write_ready(ws, catalog, pointer["data_release_id"], receipt.run_id, clock, repaired=True)
            actions.append({"action": "COMPLETED_READINESS", "run_id": pointer["updated_by_run_id"]})
    return actions
