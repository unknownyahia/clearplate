"""Backup and restore with five ordered checks (CONTRACTS section 15)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from .catalog import Catalog
from .errors import EXIT_INTEGRITY, CommandError, usage
from .health import CYCLE_LOG
from .hooks import Hooks
from .manifest import content_set_digest
from .release import verify_folder
from .sources import analyze_payload, dispositions, parse_rows
from .util import (
    csv_bytes,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json_atomic,
)
from .warehouse import REPORT_HEADERS, SourceInput, compute_reports
from .workspace import RunReceipt, Workspace, WriterLock, internal_failure

# The parts of the workspace layout (CONTRACTS section 2) that a backup leaves out on purpose, with the reason.
# Every other part is copied: tests/test_backup.py fails when the layout gains a part that is in neither (P-018).
LEFT_OUT = {
    "private/locks": "the lock file holds no data; a restored workspace makes its own",
    "private/staging": "one run's work files; they are discarded when the run ends or the next run recovers it",
}

CHECKS = (
    ("files_present", "RESTORE_MISSING_FILE"),
    ("digests", "RESTORE_DIGEST_MISMATCH"),
    ("pinned_payloads", "RESTORE_MISSING_PINNED_PAYLOAD"),
    ("releases_verify", "RESTORE_RELEASE_INVALID"),
    ("replay", "RESTORE_REPLAY_MISMATCH"),
)


def _files_under(folder: Path) -> list[Path]:
    return [path for path in sorted(folder.rglob("*")) if path.is_file()] if folder.is_dir() else []


def previous_public(ws: Workspace, current: str | None) -> str | None:
    best = None
    for manifest_path in ws.public_releases.glob("*/manifest.json"):
        manifest = read_json(manifest_path)
        public_id = manifest.get("public_release_id")
        if public_id == current or not manifest.get("published_at_utc"):
            continue
        if best is None or manifest["published_at_utc"] > best[0]:
            best = (manifest["published_at_utc"], public_id)
    return best[1] if best else None


def pinned_release_ids(ws: Workspace) -> set[str]:
    pinned = set()
    for registration in ws.research.glob("*/registration.json"):
        pinned.update(read_json(registration).get("pinned_release_ids", []))
    for origin in ws.research.glob("*/origins/*/pin.json"):
        pinned.add(read_json(origin).get("input_release_id"))
    return {release for release in pinned if release}


def backup_command(workspace: str, to: str) -> int:
    hooks = Hooks.from_env()
    ws = Workspace.open(workspace, must_exist=True)
    target = Path(to).expanduser()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise usage(f"backup target {target} exists and is not empty", "BACKUP_TARGET_NOT_EMPTY")
    receipt = RunReceipt(ws, "backup", None, hooks, hooks.now())
    lock = WriterLock(ws)
    if not lock.acquire():
        raise receipt.skipped_busy()
    catalog = Catalog(ws.catalog_path, ws.staging(receipt.run_id) / "tmp")
    try:
        receipt["run_seq"] = catalog.register_run(receipt.run_id, "backup", None, receipt["started_at_utc"])
        receipt.write()
        current = ws.current_release_id()
        if current is None:
            raise CommandError(EXIT_INTEGRITY, "BACKUP_NOTHING_TO_COPY", "the workspace has no private release")
        receipt["private_pointer_before"] = receipt["private_pointer_after"] = current
        receipt["data_release_id"] = current
        public_current = ws.current_public_id()
        receipt["public_pointer_before"] = receipt["public_pointer_after"] = public_current
        catalog.checkpoint()
        catalog.close()
        catalog = None
        chosen: list[Path] = [ws.catalog_path, ws.private_pointer]
        wal = ws.catalog_path.with_name(ws.catalog_path.name + ".wal")
        if wal.is_file():
            chosen.append(wal)
        current_manifest = read_json(ws.release_dir(current) / "manifest.json")
        releases = {current} | pinned_release_ids(ws)
        if current_manifest.get("parent_release_id") and ws.release_dir(current_manifest["parent_release_id"]).is_dir():
            releases.add(current_manifest["parent_release_id"])
        for release in sorted(releases):
            folder = ws.release_dir(release)
            if not folder.is_dir():
                continue
            chosen += _files_under(folder)
            for item in read_json(folder / "manifest.json").get("inputs", []):
                chosen.append(ws.raw_path(item["payload_sha256"]))
        for folder in ("research", "models", "ledger", "receipts", "candidates", "analysis"):
            chosen += _files_under(ws.private / folder)
        # the Step 5 decisions and the cycle's own record of its runs (P-018)
        chosen += [ws.private / "source_contract.json", ws.root / CYCLE_LOG]
        if public_current:
            chosen += [ws.public_pointer] + ([ws.status_path] if ws.status_path.is_file() else [])
            for public_id in filter(None, (public_current, previous_public(ws, public_current))):
                chosen += _files_under(ws.public_dir(public_id))
        files = {}
        for path in chosen:
            if not path.is_file():
                continue
            relative = ws.relative(path)
            if relative in files or "/staging/" in f"/{relative}" or relative.endswith(".tmp"):
                continue
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            files[relative] = sha256_file(destination)
        position_max = int(current_manifest["history_position_max"])
        write_json_atomic(
            target / "backup_manifest.json",
            {
                "created_at_utc": receipt["started_at_utc"],
                "files": dict(sorted(files.items())),
                "history_position_max": position_max,
                "private_pointer": current,
                "public_pointer": public_current,
                "schema_version": 1,
            },
        )
        receipt["history_position_max"] = position_max
        print(f"backup: {len(files)} files written to {target}")
        return receipt.finish("COMPLETED", 0)
    except CommandError as error:
        receipt.finish("FAILED", error.exit_code, error.reason_code)
        raise
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        raise internal_failure(receipt, error) from error
    finally:
        if catalog is not None:
            catalog.close()
        lock.release()


def replay_problems(root: Workspace, release_id: str) -> list[str]:
    """Rebuild the release's content digest and report files from the restored raw bytes."""
    folder = root.release_dir(release_id)
    manifest = read_json(folder / "manifest.json")
    payloads, inputs = {}, {}
    for item in manifest["inputs"]:
        payloads[item["source"]] = root.raw_path(item["payload_sha256"]).read_bytes()
    problems = []
    digest = content_set_digest({source: sha256_bytes(payload) for source, payload in payloads.items()})
    if digest != manifest["content_set_digest"]:
        problems.append("content_set_digest")
    for item in manifest["inputs"]:
        source = item["source"]
        outcome = analyze_payload(source, payloads[source])
        rows = parse_rows(source, outcome)
        level = item.get("completeness_level") or (
            "STRUCTURAL_ONLY" if item["corroboration_method"] == "none" else "CORROBORATED"
        )
        inputs[source] = SourceInput(
            source,
            item["snapshot_id"],
            item["received_at_utc"],
            level,
            manifest.get("key_modes", {}).get(source, "snapshot_local"),
            rows,
            dispositions(source, rows),
        )
    reports = compute_reports(inputs)
    for name, header in REPORT_HEADERS.items():
        if sha256_bytes(csv_bytes(header, reports[name])) != sha256_file(folder / "reports" / f"{name}.csv"):
            problems.append(f"reports/{name}.csv")
    return problems


def restore_command(source: str, workspace: str) -> int:
    hooks = Hooks.from_env()
    origin = Path(source).expanduser()
    listing_path = origin / "backup_manifest.json"
    if not listing_path.is_file():
        raise usage(f"{origin} has no backup_manifest.json")
    root = Path(workspace).expanduser()
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise usage(f"restore target {root} exists and is not empty", "RESTORE_TARGET_NOT_EMPTY")
    listing = read_json(listing_path)
    for relative in listing["files"]:
        if ".." in Path(relative).parts or Path(relative).is_absolute():
            raise usage(f"backup lists an unsafe path: {relative}")
    root.mkdir(parents=True, exist_ok=True)
    ws = Workspace.open(root)
    for relative in listing["files"]:
        if (origin / relative).is_file():
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin / relative, root / relative)
    ws.private.mkdir(parents=True, exist_ok=True)
    receipt = RunReceipt(ws, "restore", None, hooks, hooks.now())
    lock = WriterLock(ws)
    if not lock.acquire():
        raise receipt.skipped_busy()
    try:
        sequences = [read_json(p).get("run_seq") or 0 for p in ws.receipts.glob("*/run.json")]
        receipt["run_seq"] = max(sequences, default=0) + 1
        receipt.write()
        private_id, public_id = listing["private_pointer"], listing.get("public_pointer")

        def files_present():
            return [rel for rel in listing["files"] if not (root / rel).is_file()]

        def digests():
            return [rel for rel, digest in listing["files"].items() if sha256_file(root / rel) != digest]

        def pinned_payloads():
            manifest = read_json(ws.release_dir(private_id) / "manifest.json")
            return [item["source"] for item in manifest["inputs"] if not ws.raw_path(item["payload_sha256"]).is_file()]

        def releases_verify():
            problems = verify_folder(ws.release_dir(private_id), private_id)
            if public_id:
                problems += verify_folder(ws.public_dir(public_id), public_id, channel="public")
            return problems

        def replay():
            return replay_problems(ws, private_id)

        functions = {
            "files_present": files_present,
            "digests": digests,
            "pinned_payloads": pinned_payloads,
            "releases_verify": releases_verify,
            "replay": replay,
        }
        checks, failure, started_all = [], None, time.monotonic()
        for name, reason in CHECKS:
            if failure:
                checks.append({"elapsed_seconds": 0.0, "name": name, "reason_code": None, "status": "SKIPPED"})
                continue
            started = time.monotonic()
            try:
                problems = functions[name]()
            except (OSError, ValueError, KeyError) as exc:
                problems = [f"{type(exc).__name__}: {exc}"]
            checks.append(
                {
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "name": name,
                    "reason_code": reason if problems else None,
                    "status": "FAIL" if problems else "PASS",
                }
            )
            if problems:
                failure = reason
                print(f"restore: {name} failed: {problems[0]}")
        write_json_atomic(
            receipt.folder / "restore.json",
            {"checks": checks, "elapsed_seconds": round(time.monotonic() - started_all, 3), "schema_version": 1},
        )
        receipt["private_pointer_after"] = private_id
        receipt["public_pointer_after"] = public_id
        receipt["data_release_id"] = private_id
        receipt["history_position_max"] = listing.get("history_position_max", 0)
        if failure:
            return receipt.finish("FAILED", EXIT_INTEGRITY, failure)
        catalog = Catalog(ws.catalog_path, ws.staging(receipt.run_id) / "tmp")
        try:
            catalog.con.execute(
                "INSERT OR IGNORE INTO control.run VALUES (?, ?, 'restore', NULL, CAST(? AS TIMESTAMPTZ))",
                [receipt["run_seq"], receipt.run_id, receipt["started_at_utc"]],
            )
        finally:
            catalog.close()
        print(f"restore: all {len(CHECKS)} checks passed; private release {private_id}")
        return receipt.finish("COMPLETED", 0)
    except CommandError:
        raise
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        raise internal_failure(receipt, error) from error
    finally:
        shutil.rmtree(ws.staging(receipt.run_id), ignore_errors=True)
        lock.release()
