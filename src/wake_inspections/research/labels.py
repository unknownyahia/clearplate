"""The ten ordered label rules (CONTRACTS section 11)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from ..util import parse_utc

STATUSES = (
    "OBSERVED",
    "NO_OBSERVED_VISIT",
    "CONFIRMED_EXIT",
    "COVERAGE_GAP",
    "UNRESOLVED_ORDER",
    "UNRESOLVED_IDENTITY",
    "UNRESOLVED_WITHDRAWAL",
    "UNRESOLVED_SCORE",
)


def material_gap(captures: list[str], origin_utc: datetime, cutoff: datetime, material_gap_days: int) -> bool:
    """More than material_gap_days without a CORROBORATED capture inside [origin_utc, cutoff)."""
    inside = sorted(moment for moment in map(parse_utc, captures) if origin_utc <= moment < cutoff)
    marks = [origin_utc, *inside, cutoff]
    return max(later - earlier for earlier, later in zip(marks, marks[1:], strict=False)) > timedelta(
        days=material_gap_days
    )


def adjudicate(
    facility_id: str,
    versions_by_key: dict[str, list[dict]],
    evidence: list[dict],
    *,
    horizon_start: date,
    horizon_end: date,
    cutoff: datetime,
    coverage_gap: bool,
    routine_types: tuple[str, ...] | list[str],
    threshold_below: float,
) -> dict:
    """Apply rules 1-10 for one eligible facility and origin.

    ``versions_by_key`` holds every version of every visit (with ``observed_at_utc``); only versions
    received strictly before the cutoff and evidence recorded strictly before it are visible.
    """

    def result(status, label=None, target=None, used=()):
        return {
            "status": status,
            "label": label,
            "target_visit_key": target["visit_key"] if target else None,
            "target_event_date": target["event_date"] if target else None,
            "target_score": target["score"] if target and status == "OBSERVED" else None,
            "evidence_record_ids": sorted({record["record_id"] for record in used}),
        }

    if coverage_gap:
        return result("COVERAGE_GAP")
    visible_evidence = [record for record in evidence if parse_utc(record["recorded_at_utc"]) < cutoff]
    visible = {
        key: sorted((v for v in versions if parse_utc(v["observed_at_utc"]) < cutoff), key=lambda v: v["version_seq"])
        for key, versions in versions_by_key.items()
    }
    pool = {key for key, versions in visible.items() if any(v["facility_id"] == facility_id for v in versions)}
    latest = {key: visible[key][-1] for key in pool if visible[key]}
    void = {r["visit_key"] for r in visible_evidence if r["assertion"] == "VOID_EVENT_VERIFIED"}
    void_used = [r for r in visible_evidence if r["assertion"] == "VOID_EVENT_VERIFIED" and r["visit_key"] in pool]
    candidates = sorted(
        (
            v
            for key, v in latest.items()
            if key not in void
            and v["visit_type"] in routine_types
            and horizon_start <= date.fromisoformat(v["event_date"]) <= horizon_end
        ),
        key=lambda v: (v["event_date"], v["visit_key"]),
    )
    first = date.fromisoformat(candidates[0]["event_date"]) if candidates else None
    exits = [
        r
        for r in visible_evidence
        if r["assertion"] == "CONFIRMED_EXIT"
        and r.get("facility_id") == facility_id
        and date.fromisoformat(r["exit_date"]) <= horizon_end
        and (first is None or date.fromisoformat(r["exit_date"]) < first)
    ]
    if exits:
        return result("CONFIRMED_EXIT", used=exits + void_used)
    if not candidates:
        return result("NO_OBSERVED_VISIT", used=void_used)
    if sum(v["event_date"] == candidates[0]["event_date"] for v in candidates) > 1:
        return result("UNRESOLVED_ORDER", used=void_used)
    target = candidates[0]
    key = target["visit_key"]
    history = visible[key]
    used = list(void_used)
    if target["state"] == "AMBIGUOUS":
        return result("UNRESOLVED_IDENTITY", target=target, used=used)
    if target["state"] == "ABSENT":
        removals = [r for r in visible_evidence if r["assertion"] == "ADMIN_REMOVAL_VERIFIED" and r["visit_key"] == key]
        if not removals:
            return result("UNRESOLVED_WITHDRAWAL", target=target, used=used)
        used += removals
        target = [v for v in history if v["state"] == "PRESENT"][-1]
    withdrawals = [r for r in visible_evidence if r["assertion"] == "SCORE_WITHDRAWN" and r["visit_key"] == key]
    if withdrawals:
        used += withdrawals
        after = max(parse_utc(r["recorded_at_utc"]) for r in withdrawals)
        replacements = [
            v
            for v in history
            if v["state"] == "PRESENT" and v["score_status"] == "SCORED" and parse_utc(v["observed_at_utc"]) > after
        ]
        if not replacements:
            return result("UNRESOLVED_SCORE", target=target, used=used)
        target = replacements[-1]
    if target["score_status"] != "SCORED" or target["score"] is None:
        return result("UNRESOLVED_SCORE", target=target, used=used)
    label = int(Decimal(str(target["score"])) < Decimal(str(threshold_below)))
    return result("OBSERVED", label=label, target=target, used=used)
