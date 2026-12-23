"""Approval files (CONTRACTS section 14)."""

from __future__ import annotations

import json
from pathlib import Path

from .errors import EXIT_INTEGRITY, CommandError, usage
from .util import parse_utc, sha256_bytes, write_bytes_atomic

CHANNELS = ("public", "protocol", "model")
KINDS = ("human", "fixture")
FIELDS = (
    "approval_id",
    "approved_at_utc",
    "approver",
    "candidate_id",
    "channel",
    "evidence",
    "expected_previous_id",
    "kind",
    "rollback_target",
    "schema_version",
    "scope",
)


def load_approval(path: str | Path) -> tuple[dict, str]:
    """Read an approval file; returns the document and its SHA-256. A malformed file is exit 2."""
    path = Path(path)
    if not path.is_file():
        raise usage(f"approval file {path} does not exist")
    raw = path.read_bytes()
    try:
        document = json.loads(raw)
    except ValueError as exc:
        raise usage(f"approval file {path} is not JSON") from exc
    missing = [name for name in FIELDS if name not in document]
    if missing:
        raise usage(f"approval file {path} lacks {', '.join(missing)}")
    if document["schema_version"] != 1 or document["channel"] not in CHANNELS or document["kind"] not in KINDS:
        raise usage(f"approval file {path}: bad schema_version, channel or kind")
    try:
        parse_utc(str(document["approved_at_utc"]))
    except ValueError as exc:
        raise usage(f"approval file {path}: approved_at_utc is not a UTC timestamp") from exc
    if not isinstance(document["scope"], list):
        raise usage(f"approval file {path}: scope must be a list")
    return document, sha256_bytes(raw)


def archive_approval(folder: Path, path: str | Path, digest: str) -> None:
    """Keep the exact approval file a run was given in its receipt folder (CONTRACTS section 14), so the record of
    who approved what stays in the workspace even if the original file is moved or deleted. A file that changed
    since it was read is refused (exit 4, APPROVAL_CHANGED)."""
    raw = Path(path).read_bytes()
    if sha256_bytes(raw) != digest:
        raise CommandError(EXIT_INTEGRITY, "APPROVAL_CHANGED", f"approval file {path} changed while it was read")
    write_bytes_atomic(folder / "approval.json", raw)


def check_approval(
    approval: dict,
    channel: str,
    candidate_id: str,
    fixture_profile: bool = False,
    expected_previous_id: str | None = None,
    check_previous: bool = True,
    rollback_target: str | None = None,
) -> None:
    """Refuse an approval that does not name exactly this step (exit 4, APPROVAL_MISMATCH)."""

    def refuse(message: str) -> CommandError:
        return CommandError(EXIT_INTEGRITY, "APPROVAL_MISMATCH", message)

    if approval["channel"] != channel:
        raise refuse(f"approval is for channel {approval['channel']}, not {channel}")
    if approval["candidate_id"] != candidate_id:
        raise refuse(f"approval names {approval['candidate_id']}, not {candidate_id}")
    if approval["kind"] == "fixture" and not fixture_profile:
        raise refuse("fixture approvals are accepted only by the fixture profile")
    if check_previous and approval["expected_previous_id"] != expected_previous_id:
        raise refuse(f"approval expects previous {approval['expected_previous_id']}, current is {expected_previous_id}")
    if rollback_target is not None and approval["rollback_target"] != rollback_target:
        raise refuse(f"approval rollback_target is {approval['rollback_target']}, not {rollback_target}")
