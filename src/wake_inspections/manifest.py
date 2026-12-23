"""Input manifests, schema version 2 (CONTRACTS section 4), and the snapshot-set identifiers (section 7)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .errors import usage
from .util import SOURCES, UUID_RE, canonical, parse_utc, sha256_bytes

DATA_CLASSES = ("synthetic", "archived", "observed")
EVENT_KEY_MODES = ("object_id", "natural_key", "snapshot_local")
METHODS = ("declared_count", "arcgis_layer_count", "none")
DEFAULT_POLICY = {"contract": "sources-1", "history": "history-1", "quality": "quality-1", "transform": "transform-1"}


@dataclass(frozen=True)
class Member:
    source: str
    snapshot_id: str
    path: Path
    file: str
    payload_sha256: str
    bytes: int
    received_at_utc: str
    method: str
    count_before: int | None
    count_after: int | None
    pull_id: str

    @property
    def corroboration(self) -> dict:
        return {"count_after": self.count_after, "count_before": self.count_before, "method": self.method}


@dataclass(frozen=True)
class SnapshotSet:
    pull_id: str
    members: dict[str, Member]

    @property
    def ordered(self) -> list[Member]:
        """Members in manifest order is not guaranteed; receipts and digests use source order."""
        return [self.members[source] for source in SOURCES]

    @property
    def snapshot_set_id(self) -> str:
        return snapshot_set_id({s: (m.snapshot_id, m.payload_sha256) for s, m in self.members.items()})

    @property
    def content_set_digest(self) -> str:
        return content_set_digest({s: m.payload_sha256 for s, m in self.members.items()})

    @property
    def received_max(self) -> str:
        return max(m.received_at_utc for m in self.members.values())


@dataclass(frozen=True)
class InputManifest:
    path: Path | None
    sha256: str | None
    data_class: str
    key_modes: dict[str, str]
    policy_versions: dict[str, str]
    snapshot_sets: list[SnapshotSet] = field(default_factory=list)
    member_order: list[list[str]] = field(default_factory=list)

    @property
    def latest_received(self) -> str:
        return max(s.received_max for s in self.snapshot_sets)


def snapshot_set_id(members: dict[str, tuple[str, str]]) -> str:
    return sha256_bytes(canonical([[s, sid, digest] for s, (sid, digest) in sorted(members.items())]))


def content_set_digest(digests: dict[str, str]) -> str:
    return sha256_bytes(canonical([[s, digest] for s, digest in sorted(digests.items())]))


def load_manifest(path: Path) -> InputManifest:
    """Read and validate an input manifest; any problem is exit 2 (invalid configuration)."""
    path = Path(path)
    if not path.is_file():
        raise usage(f"input manifest {path} does not exist")
    raw = path.read_bytes()
    try:
        document = json.loads(raw)
    except ValueError as exc:
        raise usage(f"input manifest {path} is not JSON: {exc}") from exc
    return parse_manifest(document, path.parent, path, sha256_bytes(raw))


def parse_manifest(document: dict, base: Path, path: Path | None = None, digest: str | None = None) -> InputManifest:
    def need(condition: bool, message: str) -> None:
        if not condition:
            raise usage(f"input manifest: {message}")

    need(isinstance(document, dict), "the top level must be an object")
    need(document.get("schema_version") == 2, "schema_version must be 2")
    need(document.get("data_class") in DATA_CLASSES, f"data_class must be one of {DATA_CLASSES}")
    modes = document.get("key_modes") or {}
    need(isinstance(modes, dict), "key_modes must be an object")
    modes = {"inspections": "snapshot_local", "violations": "snapshot_local", "inventory": "facility_id", **modes}
    for source in ("inspections", "violations"):
        need(modes[source] in EVENT_KEY_MODES, f"key_modes.{source} must be one of {EVENT_KEY_MODES}")
    need(modes["inventory"] == "facility_id", "key_modes.inventory must be facility_id")
    policy = {**DEFAULT_POLICY, **(document.get("policy_versions") or {})}
    sets = document.get("snapshot_sets")
    need(isinstance(sets, list) and sets, "snapshot_sets must be a non-empty list")
    parsed_sets, order = [], []
    for number, item in enumerate(sets, 1):
        need(isinstance(item, dict), f"snapshot set {number} must be an object")
        pull_id = str(item.get("pull_id") or f"set-{number}")
        members = item.get("members")
        need(isinstance(members, list), f"snapshot set {number} needs a members list")
        found: dict[str, Member] = {}
        names = []
        for entry in members:
            need(isinstance(entry, dict), f"snapshot set {number}: each member must be an object")
            source = entry.get("source")
            need(source in SOURCES, f"snapshot set {number}: unknown source {source!r}")
            need(source not in found, f"snapshot set {number}: more than one {source} member")
            snapshot_id = str(entry.get("snapshot_id", ""))
            need(bool(UUID_RE.fullmatch(snapshot_id)), f"{source}: snapshot_id must be a lowercase UUID")
            payload_digest = str(entry.get("payload_sha256", ""))
            need(
                len(payload_digest) == 64 and all(c in "0123456789abcdef" for c in payload_digest),
                f"{source}: bad payload_sha256",
            )
            need(isinstance(entry.get("bytes"), int) and entry["bytes"] >= 0, f"{source}: bytes must be an integer")
            received = entry.get("received_at_utc")
            try:
                parse_utc(str(received))
            except ValueError:
                need(False, f"{source}: received_at_utc must be a UTC timestamp")
            corroboration = entry.get("corroboration") or {"method": "none"}
            method = corroboration.get("method")
            need(method in METHODS, f"{source}: corroboration.method must be one of {METHODS}")
            before, after = corroboration.get("count_before"), corroboration.get("count_after")
            if method == "none":
                before = after = None
            else:
                need(isinstance(before, int) and isinstance(after, int), f"{source}: counts must be integers")
            file_name = str(entry.get("file", ""))
            need(bool(file_name), f"{source}: file is required")
            found[source] = Member(
                source=source,
                snapshot_id=snapshot_id,
                path=(base / file_name),
                file=file_name,
                payload_sha256=payload_digest,
                bytes=int(entry["bytes"]),
                received_at_utc=str(received),
                method=method,
                count_before=before,
                count_after=after,
                pull_id=pull_id,
            )
            names.append(source)
        need(set(found) == set(SOURCES), f"snapshot set {number} needs exactly one member per source")
        parsed_sets.append(SnapshotSet(pull_id=pull_id, members=found))
        order.append(names)
    return InputManifest(
        path=path,
        sha256=digest,
        data_class=document["data_class"],
        key_modes=modes,
        policy_versions=policy,
        snapshot_sets=parsed_sets,
        member_order=order,
    )


def manifest_document(data_class: str, key_modes: dict, policy_versions: dict, sets: list[dict]) -> dict:
    """Build a schema-2 manifest document (used by live captures so they can be replayed)."""
    return {
        "data_class": data_class,
        "key_modes": key_modes,
        "policy_versions": policy_versions,
        "schema_version": 2,
        "snapshot_sets": sets,
    }
