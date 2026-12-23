"""Version history (CONTRACTS section 7)."""

from __future__ import annotations

from decimal import Decimal

from wake_inspections.history import derive_versions, fingerprint


def row(
    oid: int,
    facility: str = "000001",
    day: str = "2024-02-01",
    score: str | None = "94",
    kind="1 - INSPECTION",
    reason=None,
    ordinal: int | None = None,
) -> dict:
    return {
        "ordinal": ordinal or oid,
        "record_id": str(oid),
        "facility_id": facility,
        "event_date": day,
        "visit_type_raw": kind,
        "visit_type": "ROUTINE" if kind == "1 - INSPECTION" else "FOLLOW_UP",
        "score": Decimal(score) if score else None,
        "score_status": "SCORED" if score else "BLANK",
        "score_text": score or "",
        "reason": reason,
    }


def apply(latest: dict, rows: list[dict], position: int, corroborated: bool = True, mode: str = "object_id"):
    versions = derive_versions(
        latest, rows, mode, f"snap-{position}", f"2024-02-0{position}T12:00:00Z", position, corroborated
    )
    for version in versions:
        latest[version["visit_key"]] = version
    return versions


def kinds(versions):
    return [(v["visit_key"], v["change_kind"], v["state"], v["version_seq"]) for v in versions]


def test_added_corrected_absent_returned():
    latest: dict = {}
    assert kinds(apply(latest, [row(1), row(2)], 1)) == [
        ("inspections:oid:1", "ADDED", "PRESENT", 1),
        ("inspections:oid:2", "ADDED", "PRESENT", 1),
    ]
    assert apply(latest, [row(1), row(2)], 2) == []  # unchanged
    assert kinds(apply(latest, [row(1, score="97")], 3)) == [
        ("inspections:oid:1", "CORRECTED", "PRESENT", 2),
        ("inspections:oid:2", "ABSENT", "ABSENT", 2),
    ]
    assert latest["inspections:oid:2"]["score"] == "94.00"  # ABSENT repeats the last PRESENT values
    assert kinds(apply(latest, [row(1, score="97"), row(2, score="91")], 4)) == [
        ("inspections:oid:2", "RETURNED", "PRESENT", 3)
    ]


def test_structural_only_snapshots_record_no_absence():
    latest: dict = {}
    apply(latest, [row(1), row(2)], 1)
    assert apply(latest, [row(1)], 2, corroborated=False) == []


def test_reassigned_key_is_frozen():
    latest: dict = {}
    apply(latest, [row(1)], 1)
    assert kinds(apply(latest, [row(1, facility="000009")], 2)) == [
        ("inspections:oid:1", "KEY_REASSIGNED", "AMBIGUOUS", 2)
    ]
    assert apply(latest, [row(1, facility="000001", score="99")], 3) == []
    assert apply(latest, [], 4) == []


def test_invalid_scores_enter_history_but_other_quarantines_do_not():
    latest: dict = {}
    versions = apply(latest, [row(1, score=None, reason="INVALID_SCORE"), row(2, reason="INVALID_EVENT_DATE")], 1)
    assert [v["visit_key"] for v in versions] == ["inspections:oid:1"]


def test_snapshot_local_mode_produces_no_rows_and_natural_key_duplicates_are_ambiguous():
    assert apply({}, [row(1)], 1, mode="snapshot_local") == []
    versions = apply({}, [row(1, score="94"), row(2, score="90")], 1, mode="natural_key")
    assert kinds(versions) == [("inspections:nk:000001|2024-02-01|ROUTINE", "KEY_REASSIGNED", "AMBIGUOUS", 1)]


def test_fingerprint_uses_raw_type_and_score_text():
    assert fingerprint(row(1)) != fingerprint(row(1, kind="2 - RE-INSPECTION"))
    assert fingerprint(row(1, score="94")) != fingerprint(row(1, score="94.0"))
