"""Visit identity and version history (CONTRACTS section 7)."""

from __future__ import annotations

from .util import canonical, quantize, sha256_bytes


def visit_key(mode: str, row: dict, snapshot_id: str) -> str:
    if mode == "object_id":
        return f"inspections:oid:{row['record_id']}"
    if mode == "natural_key":
        return f"inspections:nk:{row['facility_id']}|{row['event_date']}|{row['visit_type']}"
    return f"inspections:row:{snapshot_id}:{row['ordinal']}"


def event_key(source: str, mode: str, row: dict, snapshot_id: str) -> str:
    """Gold fact key of an event in its source's key mode (inspection_id, violation_id)."""
    if source == "inspections":
        return visit_key(mode, row, snapshot_id)
    if mode == "object_id":
        return f"violations:oid:{row['record_id']}"
    if mode == "natural_key":
        return (
            f"violations:nk:{row['facility_id']}|{row['event_date']}|{row.get('violation_code') or ''}|{row['ordinal']}"
        )
    return f"violations:row:{snapshot_id}:{row['ordinal']}"


def identity_status(mode: str) -> str:
    return {"object_id": "VERIFIED_KEY", "natural_key": "NATURAL_KEY"}.get(mode, "SNAPSHOT_LOCAL")


def fingerprint(row: dict) -> str:
    return sha256_bytes(canonical([row["facility_id"], row["event_date"], row["visit_type_raw"], row["score_text"]]))


def score_text(row: dict) -> str | None:
    return (
        quantize(row["score"], "0.01") if row.get("score_status") == "SCORED" and row.get("score") is not None else None
    )


def _order(key: str):
    tail = key.rsplit(":", 1)[-1]
    return (0, int(tail), key) if tail.isdigit() else (1, 0, key)


def derive_versions(
    latest: dict[str, dict],
    rows: list[dict],
    mode: str,
    snapshot_id: str,
    received_at_utc: str,
    position: int,
    corroborated: bool,
) -> list[dict]:
    """New silver.visit_version rows for one applied inspections snapshot.

    ``latest`` maps visit_key to its latest version; ``rows`` are the snapshot's parsed rows. Rows
    with no quarantine reason, or only INVALID_SCORE, enter history (a later row with the same key
    wins). Only object_id and natural_key modes produce rows.
    """
    if mode not in ("object_id", "natural_key"):
        return []
    current: dict[str, dict] = {}
    duplicated: set[str] = set()
    for row in rows:
        if row["reason"] not in (None, "INVALID_SCORE"):
            continue
        key = visit_key(mode, row, snapshot_id)
        if mode == "natural_key" and key in current and fingerprint(current[key]) != fingerprint(row):
            duplicated.add(key)
        current[key] = row
    output = []
    for key in sorted(set(current) | set(latest), key=_order):
        old = latest.get(key)
        if old is not None and old["state"] == "AMBIGUOUS":
            continue  # frozen after a reassignment
        new = current.get(key)
        if new is not None and (key in duplicated or (old is not None and new["facility_id"] != old["facility_id"])):
            # the same key now names a different facility, or a natural key is duplicated in one capture
            kind, state, values = "KEY_REASSIGNED", "AMBIGUOUS", new
        elif new is not None and old is None:
            kind, state, values = "ADDED", "PRESENT", new
        elif new is not None and old["state"] == "ABSENT":
            kind, state, values = "RETURNED", "PRESENT", new
        elif new is not None and fingerprint(new) != old["row_fingerprint"]:
            kind, state, values = "CORRECTED", "PRESENT", new
        elif new is None and old is not None and old["state"] == "PRESENT" and corroborated:
            kind, state, values = "ABSENT", "ABSENT", None
        else:
            continue
        if values is None:  # ABSENT repeats the last PRESENT values
            version = {
                name: old[name]
                for name in (
                    "facility_id",
                    "event_date",
                    "visit_type_raw",
                    "visit_type",
                    "score",
                    "score_status",
                    "row_fingerprint",
                )
            }
        else:
            version = {
                "facility_id": values["facility_id"],
                "event_date": values["event_date"],
                "visit_type_raw": values["visit_type_raw"],
                "visit_type": values["visit_type"],
                "score": score_text(values),
                "score_status": values["score_status"],
                "row_fingerprint": fingerprint(values),
            }
        version.update(
            {
                "visit_key": key,
                "version_seq": (int(old["version_seq"]) + 1) if old else 1,
                "history_position": position,
                "snapshot_id": snapshot_id,
                "received_at_utc": received_at_utc,
                "change_kind": kind,
                "state": state,
            }
        )
        output.append(version)
    return output
