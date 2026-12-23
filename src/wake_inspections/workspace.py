"""Workspace layout, the writer lock and run receipts (CONTRACTS sections 2, 3 and 6)."""

from __future__ import annotations

import fcntl
import os
import sys
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from . import CODE_REVISION
from .errors import EXIT_BUSY, EXIT_INTEGRITY, CommandError, usage
from .hooks import Hooks
from .util import RELEASE_ID_RE, UUID_RE, read_json, utc_text, write_json_atomic


class Workspace:
    """Paths under --workspace PATH. Only the worker writes; the dashboard reads public/ only."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.private = self.root / "private"
        self.public = self.root / "public"

    @classmethod
    def open(cls, text: str | Path, must_exist: bool = False) -> Workspace:
        root = Path(text).expanduser()
        if root.exists() and not root.is_dir():
            raise usage(f"workspace {root} exists and is not a directory")
        if must_exist and not (root / "private").is_dir():
            raise usage(f"workspace {root} has no private/ folder")
        return cls(root.resolve() if root.exists() else root.absolute())

    # private paths
    @property
    def catalog_path(self) -> Path:
        return self.private / "catalog.duckdb"

    @property
    def lock_path(self) -> Path:
        return self.private / "locks" / "writer.lock"

    @property
    def receipts(self) -> Path:
        return self.private / "receipts"

    def receipt_dir(self, run_id: str) -> Path:
        return self.receipts / run_id

    def staging(self, run_id: str) -> Path:
        return self.private / "staging" / run_id

    @property
    def releases(self) -> Path:
        return self.private / "releases"

    def release_dir(self, release_id: str) -> Path:
        return self.releases / check_release_id(release_id)

    @property
    def failed_releases(self) -> Path:
        return self.releases / ".failed"

    @property
    def private_pointer(self) -> Path:
        return self.private / "current.json"

    def raw_path(self, digest: str) -> Path:
        return self.private / "raw" / "sha256" / digest[:2] / f"{digest}.csv"

    @property
    def research(self) -> Path:
        return self.private / "research"

    @property
    def models(self) -> Path:
        return self.private / "models"

    @property
    def ledger(self) -> Path:
        return self.private / "ledger"

    # public paths
    @property
    def public_releases(self) -> Path:
        return self.public / "releases"

    def public_dir(self, public_release_id: str) -> Path:
        return self.public_releases / check_release_id(public_release_id)

    @property
    def public_pointer(self) -> Path:
        return self.public / "current.json"

    @property
    def status_path(self) -> Path:
        return self.public / "status.json"

    def relative(self, path: Path) -> str:
        return Path(path).relative_to(self.root).as_posix()

    def inside(self, path: Path) -> Path:
        """Resolve a path and refuse one that leaves the workspace (traversal or symbolic links)."""
        resolved = Path(path).resolve()
        root = self.root.resolve()
        if resolved != root and root not in resolved.parents:
            raise usage(f"{path} resolves outside the workspace")
        return resolved

    def current_release_id(self) -> str | None:
        return read_json(self.private_pointer)["data_release_id"] if self.private_pointer.is_file() else None

    def current_public_id(self) -> str | None:
        return read_json(self.public_pointer)["public_release_id"] if self.public_pointer.is_file() else None


def check_release_id(text: str) -> str:
    if not RELEASE_ID_RE.fullmatch(str(text)):
        raise usage(f"not a release ID: {text!r}")
    return str(text)


def check_run_id(text: str) -> str:
    if not UUID_RE.fullmatch(str(text)):
        raise usage(f"not a run ID: {text!r}")
    return str(text)


class WriterLock:
    """fcntl.flock(LOCK_EX | LOCK_NB) on private/locks/writer.lock; never waits."""

    def __init__(self, workspace: Workspace) -> None:
        self.path = workspace.lock_path
        self.fd: int | None = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return False
        self.fd = fd
        return True

    def release(self) -> None:
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


class RunReceipt:
    """private/receipts/<run_id>/run.json: written STARTED once the lock is held, replaced atomically at the end."""

    def __init__(
        self,
        workspace: Workspace,
        command: str,
        profile: str | None,
        hooks: Hooks,
        started: datetime,
        manifest_sha256: str | None = None,
        config_digest: str = "",
    ) -> None:
        self.workspace = workspace
        self.hooks = hooks
        self.data = {
            "schema_version": 1,
            "run_id": str(uuid.uuid4()),
            "run_seq": None,
            "command": command,
            "profile": profile,
            "input_manifest_sha256": manifest_sha256,
            "started_at_utc": utc_text(started),
            "ended_at_utc": None,
            "clock_source": hooks.clock_source,
            "status": "STARTED",
            "exit_code": None,
            "reason_code": None,
            "failpoint": hooks.failpoint,
            "snapshot_ids": [],
            "new_observations": 0,
            "content_set_digest": None,
            "history_position_max": 0,
            "data_release_id": None,
            "private_pointer_before": None,
            "private_pointer_after": None,
            "public_pointer_before": None,
            "public_pointer_after": None,
            "recovered_runs": [],
            "warnings": [],
            "code_revision": CODE_REVISION,
            "config_digest": config_digest,
        }

    @property
    def run_id(self) -> str:
        return self.data["run_id"]

    @property
    def folder(self) -> Path:
        return self.workspace.receipt_dir(self.run_id)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value) -> None:
        self.data[key] = value

    def warn(self, code: str) -> None:
        if code not in self.data["warnings"]:
            self.data["warnings"].append(code)

    def write(self) -> None:
        write_json_atomic(self.folder / "run.json", self.data)

    def finish(self, status: str, exit_code: int, reason_code: str | None = None, ended: datetime | None = None) -> int:
        self.data.update(
            {
                "status": status,
                "exit_code": exit_code,
                "reason_code": reason_code,
                "ended_at_utc": utc_text(ended or self.hooks.now()),
            }
        )
        self.write()
        return exit_code

    def skipped_busy(self) -> CommandError:
        """A busy run writes its receipt directly, with no run_seq, and exits 75."""
        self.data["failpoint"] = None
        self.finish("SKIPPED_BUSY", EXIT_BUSY)
        return CommandError(EXIT_BUSY, None, "writer lock busy")


def internal_failure(receipt: RunReceipt, error: Exception) -> CommandError:
    """An exception no rule anticipated: print it, close the receipt FAILED (exit 4, INTERNAL_ERROR) and return
    the error to raise, so that no run is left STARTED by anything short of a killed process."""
    traceback.print_exception(error, file=sys.stderr)
    if receipt["status"] == "STARTED":
        receipt.finish("FAILED", EXIT_INTEGRITY, "INTERNAL_ERROR")
    return CommandError(EXIT_INTEGRITY, "INTERNAL_ERROR", f"internal error ({type(error).__name__}): {error}")


def started_receipts(workspace: Workspace, exclude: str) -> list[dict]:
    """Receipts of other runs that never finished (status still STARTED), oldest first."""
    found = []
    if not workspace.receipts.is_dir():
        return found
    for folder in workspace.receipts.iterdir():
        path = folder / "run.json"
        if folder.name == exclude or not path.is_file():
            continue
        try:
            receipt = read_json(path)
        except ValueError:
            continue
        if receipt.get("status") == "STARTED":
            found.append(receipt)
    return sorted(found, key=lambda item: (item.get("run_seq") or 0, item.get("started_at_utc") or ""))
