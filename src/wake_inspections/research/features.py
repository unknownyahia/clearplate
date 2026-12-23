"""Eligibility, features-v1 and feature provenance for one origin (CONTRACTS section 10)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from ..util import parse_utc
from .protocol import Protocol

FEATURE_COLUMNS = [
    "last_routine_score",
    "days_since_routine",
    "mean_score_365d",
    "min_score_365d",
    "sd_score_365d",
    "scored_routine_365d",
    "routine_visits_365d",
    "followup_visits_365d",
    "score_trend",
    "origin_month",
    "available_history_days",
]
FEATURE_TYPES = {
    "last_routine_score": "DOUBLE",
    "days_since_routine": "INTEGER",
    "mean_score_365d": "DOUBLE",
    "min_score_365d": "DOUBLE",
    "sd_score_365d": "DOUBLE",
    "scored_routine_365d": "INTEGER",
    "routine_visits_365d": "INTEGER",
    "followup_visits_365d": "INTEGER",
    "score_trend": "DOUBLE",
    "origin_month": "INTEGER",
    "available_history_days": "INTEGER",
}
ELIGIBILITY_REASONS = (
    "ELIGIBLE",
    "NO_SCORED_ROUTINE_IN_LOOKBACK",
    "CONFIRMED_EXIT",
    "AMBIGUOUS_IDENTITY",
    "TYPE_NOT_COVERED",
)


@dataclass
class OriginInputs:
    origin: date
    versions: list[dict]  # latest version per visit dated before the origin, any state
    inventory: dict[str, str]  # facility_id -> facility type in the pinned release
    exits: dict[str, date]  # CONFIRMED_EXIT records visible when the view was taken
    pin_time: datetime


def _score(version: dict) -> float | None:
    return float(Decimal(version["score"])) if version["score_status"] == "SCORED" and version["score"] else None


def facility_features(protocol: Protocol, origin: date, versions: list[dict]) -> tuple[dict, dict[str, set[str]]]:
    """features-v1 for one facility from its PRESENT versions dated before the origin.

    Returns the feature values and, per contributing visit_key, the feature families it fed.
    """
    window_start = origin - timedelta(days=365)
    routine = [v for v in versions if v["visit_type"] in protocol.routine_types]
    scored_routine = sorted((v for v in routine if _score(v) is not None), key=lambda v: v["event_date"])
    families: dict[str, set[str]] = {}
    values: dict = {name: None for name in FEATURE_COLUMNS}
    values["origin_month"] = origin.month
    if scored_routine:
        last_date = scored_routine[-1]["event_date"]
        same_day = [v for v in scored_routine if v["event_date"] == last_date]
        scores = {_score(v) for v in same_day}
        values["last_routine_score"] = scores.pop() if len(scores) == 1 else None  # unresolved same-day order
        values["days_since_routine"] = (origin - date.fromisoformat(last_date)).days
        for v in same_day:
            families.setdefault(v["visit_key"], set()).add("last_routine")
    in_window = [v for v in versions if window_start.isoformat() <= v["event_date"] < origin.isoformat()]
    window_routine = [v for v in in_window if v["visit_type"] in protocol.routine_types]
    window_scores = [(v["event_date"], _score(v)) for v in window_routine if _score(v) is not None]
    values["routine_visits_365d"] = len(window_routine)
    values["scored_routine_365d"] = len(window_scores)
    values["followup_visits_365d"] = sum(v["visit_type"] == "FOLLOW_UP" for v in in_window)
    if window_scores:
        numbers = [score for _, score in window_scores]
        values["mean_score_365d"] = sum(numbers) / len(numbers)
        values["min_score_365d"] = min(numbers)
        if len(numbers) >= 2:
            mean = values["mean_score_365d"]
            values["sd_score_365d"] = math.sqrt(sum((x - mean) ** 2 for x in numbers) / (len(numbers) - 1))
        by_date: dict[str, list[float]] = {}
        for day, score in window_scores:
            by_date.setdefault(day, []).append(score)
        dated = sorted(by_date.items())[-5:]
        if len(dated) >= 3:
            xs = [(date.fromisoformat(day) - origin).days / 30.0 for day, _ in dated]
            ys = [sum(scores) / len(scores) for _, scores in dated]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            denominator = sum((x - mx) ** 2 for x in xs)
            values["score_trend"] = (
                sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / denominator if denominator else None
            )
    for v in in_window:
        families.setdefault(v["visit_key"], set()).add("window_365d")
    if versions:
        earliest = min(versions, key=lambda v: (v["event_date"], v["visit_key"]))
        values["available_history_days"] = (origin - date.fromisoformat(earliest["event_date"])).days
        families.setdefault(earliest["visit_key"], set()).add("history_depth")
    return values, families


def compute_origin(protocol: Protocol, inputs: OriginInputs) -> tuple[list[dict], list[dict], list[dict]]:
    """Eligibility, feature and provenance rows for every facility in the origin's universe."""
    origin = inputs.origin
    lookback = protocol.lookback_start(origin).isoformat()
    present: dict[str, list[dict]] = {}
    ambiguous: set[str] = set()
    by_key = {}
    for version in inputs.versions:
        by_key[version["visit_key"]] = version
        if version["state"] == "PRESENT":
            present.setdefault(version["facility_id"], []).append(version)
        elif version["state"] == "AMBIGUOUS" and version["event_date"] >= lookback:
            ambiguous.add(version["facility_id"])
    universe = sorted(
        {f for f, vs in present.items() if any(v["event_date"] >= lookback for v in vs)}
        | set(inputs.inventory)
        | ambiguous
    )
    eligibility, features, provenance = [], [], []
    for facility in universe:
        versions = present.get(facility, [])
        returning = any(
            v["event_date"] >= lookback and v["visit_type"] in protocol.routine_types and _score(v) is not None
            for v in versions
        )
        facility_type = inputs.inventory.get(facility)
        if facility in inputs.exits and inputs.exits[facility] < origin:
            reason = "CONFIRMED_EXIT"
        elif protocol.covered_facility_types and facility_type not in protocol.covered_facility_types:
            reason = "TYPE_NOT_COVERED"
        elif facility in ambiguous:
            reason = "AMBIGUOUS_IDENTITY"
        elif not returning:
            reason = "NO_SCORED_ROUTINE_IN_LOOKBACK"
        else:
            reason = "ELIGIBLE"
        eligibility.append(
            {
                "facility_id": facility,
                "cohort": "RETURNING" if returning else "COLD_START",
                "eligible": reason == "ELIGIBLE",
                "eligibility_reason": reason,
            }
        )
        values, families = facility_features(protocol, origin, versions)
        contributing = [by_key[key] for key in families]
        values.update(
            {
                "facility_id": facility,
                "earliest_contributing_date": min((v["event_date"] for v in contributing), default=None),
                "latest_contributing_date": max((v["event_date"] for v in contributing), default=None),
                "latest_contributing_ready_at_utc": max((v["ready_at_utc"] for v in contributing), default=None),
            }
        )
        features.append(values)
        for key in sorted(families):
            version = by_key[key]
            provenance.append(
                {
                    "facility_id": facility,
                    "visit_key": key,
                    "version_seq": version["version_seq"],
                    "history_position": version["history_position"],
                    "ready_at_utc": version["ready_at_utc"],
                    "feature_family": ",".join(sorted(families[key])),
                }
            )
    return eligibility, features, provenance


def availability_problems(features: list[dict], provenance: list[dict], origin: date, pin_time: datetime) -> list[str]:
    """The feature validator: no contributing event on or after the origin, none available after the pin."""
    problems = []
    for row in features:
        if row["latest_contributing_date"] and row["latest_contributing_date"] >= origin.isoformat():
            problems.append(f"{row['facility_id']}: contributing event on or after the origin")
    for row in provenance:
        if row["ready_at_utc"] and parse_utc(row["ready_at_utc"]) >= pin_time:
            problems.append(f"{row['facility_id']}: {row['visit_key']} became available after the pin")
    return problems
