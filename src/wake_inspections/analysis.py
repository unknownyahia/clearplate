"""Step 6 historical analysis (PROJECT_PLAN section 6; CONTRACTS section 18).

``analysis --protocol PATH`` reads one private release and writes
``private/analysis/<protocol_id>/<data_release_id>/`` with ``results.json``, ``tables/<name>.csv`` and ``report.md``.
Every measure is defined in ``REGISTRY`` and every parameter comes from the protocol file, so the output can be rebuilt
from the release alone. The populations are ``latest`` (the release as captured) and ``stable_panel`` (facilities with a
scored routine visit in both panel years); ``observed_history`` and ``high_coverage`` equal ``latest`` until several
months of captures exist.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import tomllib
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from .errors import usage
from .util import connect, sql_quote, utc_text, write_json_atomic
from .workspace import check_release_id

FIELDS = {
    "protocol_id": str,
    "status": str,
    "first_year": int,
    "last_year": int,
    "panel_start": int,
    "panel_end": int,
    "threshold_below": (int, float),
    "low_threshold": (int, float),
    "quantiles": list,
    "routine_types": list,
    "follow_up_types": list,
    "follow_up_window_days": int,
    "form_switch": str,
    "small_group_facilities": int,
    "bootstrap_replicates": int,
    "bootstrap_seed": int,
    "reference_exports": str,
}
REGISTRY = {
    "routine_visits": ("count", "Routine inspection visits with a valid score in the year"),
    "facilities": ("count", "Distinct facilities with a scored routine visit in the year"),
    "mean_visit_weighted": ("points", "Mean routine score, each visit weighted equally"),
    "mean_facility_weighted": ("points", "Mean over facilities of each facility's mean routine score in the year"),
    "q10": ("points", "10th percentile of routine scores (linear interpolation)"),
    "q25": ("points", "25th percentile of routine scores"),
    "q50": ("points", "Median routine score"),
    "q75": ("points", "75th percentile of routine scores"),
    "q90": ("points", "90th percentile of routine scores"),
    "share_below": ("share", "Share of routine visits scoring below the protocol threshold (96)"),
    "share_low": ("share", "Share of routine visits scoring below the low threshold (90)"),
    "zero_scores": ("count", "Routine visits recorded with a score of 0, kept and flagged"),
    "follow_up_visits": ("count", "Follow-up visits with a valid score in the year"),
    "mean_follow_up": ("points", "Mean follow-up score"),
    "violation_rows": ("count", "Violation rows dated in the year"),
    "violations_per_visit": ("ratio", "Violation rows divided by scored visits of every type in the year"),
    "listed_visits": ("count", "Scored visits of every type by facilities on the release's latest inventory"),
    "violations_per_listed_visit": (
        "ratio",
        "Violation rows of facilities on the latest inventory divided by their scored visits; the violations feed "
        "keeps records only for listed facilities, so this is the ratio that compares across years",
    ),
    "known_code_share": ("share", "Share of violation rows with a violation code"),
    "facilities_with_violations": ("count", "Distinct facilities with a violation row in the year"),
    "deducted_visits": ("count", "Scored routine visits below 100, so at least one violation was recorded"),
    "deducted_without_records": (
        "share",
        "Share of deducted visits whose facility has no violation row in the release",
    ),
    "visits_not_listed": ("share", "Share of routine visits by facilities missing from the release's latest inventory"),
}


@dataclass(frozen=True)
class AnalysisProtocol:
    protocol_id: str
    status: str
    first_year: int
    last_year: int
    panel_start: int
    panel_end: int
    threshold_below: float
    low_threshold: float
    quantiles: tuple[float, ...]
    routine_types: tuple[str, ...]
    follow_up_types: tuple[str, ...]
    follow_up_window_days: int
    form_switch: date
    small_group_facilities: int
    bootstrap_replicates: int
    bootstrap_seed: int
    reference_exports: Path | None
    sha256: str
    path: Path


def load_analysis_protocol(path: str | Path) -> AnalysisProtocol:
    path = Path(path)
    if not path.is_file():
        raise usage(f"protocol file {path} does not exist")
    raw = path.read_bytes()
    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise usage(f"{path} is not valid TOML: {exc}") from exc
    for name, kind in FIELDS.items():
        if name not in document or isinstance(document[name], bool) or not isinstance(document[name], kind):
            raise usage(f"{path}: {name} is missing or has the wrong type")
    if not document["first_year"] <= document["panel_start"] < document["panel_end"] <= document["last_year"]:
        raise usage(f"{path}: need first_year <= panel_start < panel_end <= last_year")
    if document["status"] not in ("exploratory", "confirmatory"):
        raise usage(f"{path}: status must be exploratory or confirmatory")
    reference = (path.parent / document["reference_exports"]).resolve() if document["reference_exports"] else None
    return AnalysisProtocol(
        protocol_id=document["protocol_id"],
        status=document["status"],
        first_year=document["first_year"],
        last_year=document["last_year"],
        panel_start=document["panel_start"],
        panel_end=document["panel_end"],
        threshold_below=float(document["threshold_below"]),
        low_threshold=float(document["low_threshold"]),
        quantiles=tuple(float(q) for q in document["quantiles"]),
        routine_types=tuple(document["routine_types"]),
        follow_up_types=tuple(document["follow_up_types"]),
        follow_up_window_days=document["follow_up_window_days"],
        form_switch=date.fromisoformat(document["form_switch"]),
        small_group_facilities=document["small_group_facilities"],
        bootstrap_replicates=document["bootstrap_replicates"],
        bootstrap_seed=document["bootstrap_seed"],
        reference_exports=reference,
        sha256=hashlib.sha256(raw).hexdigest(),
        path=path,
    )


# ----------------------------------------------------------------------------- data


@dataclass
class Visits:
    """Scored visits of one release as arrays (one entry per fact_inspection row with score_status SCORED)."""

    facility: np.ndarray  # integer codes
    day: np.ndarray  # datetime64[D]
    year: np.ndarray
    month: np.ndarray
    kind: np.ndarray  # "ROUTINE", "FOLLOW_UP", ...
    score: np.ndarray
    facility_ids: np.ndarray  # code -> facility_id (never written out)


def load_release(folder: Path) -> tuple[Visits, list[tuple], dict[str, str]]:
    tables = folder / "tables"
    con = connect()
    try:
        rows = con.execute(
            "SELECT facility_id, inspection_date, visit_type, CAST(score AS DOUBLE) FROM read_parquet("
            f"{sql_quote(str(tables / 'fact_inspection.parquet'))}) WHERE score_status = 'SCORED' "
            "AND inspection_date IS NOT NULL ORDER BY facility_id, inspection_date"
        ).fetchall()
        violations = con.execute(
            "SELECT facility_id, CAST(year(violation_date) AS INTEGER), violation_date, code_status = 'KNOWN' "
            f"FROM read_parquet({sql_quote(str(tables / 'fact_violation.parquet'))}) WHERE violation_date IS NOT NULL"
        ).fetchall()
        inventory = dict(
            con.execute(
                "SELECT facility_id, coalesce(facility_type, 'UNSPECIFIED') FROM read_parquet("
                f"{sql_quote(str(tables / 'facility_inventory.parquet'))})"
            ).fetchall()
        )
    finally:
        con.close()
    ids, codes = np.unique(np.array([r[0] for r in rows], dtype=object), return_inverse=True)
    days = np.array([r[1] for r in rows], dtype="datetime64[D]")
    years = days.astype("datetime64[Y]").astype(int) + 1970
    months = days.astype("datetime64[M]").astype(int) % 12 + 1
    visits = Visits(
        facility=codes.astype(np.int64),
        day=days,
        year=years,
        month=months,
        kind=np.array([r[2] for r in rows], dtype=object),
        score=np.array([r[3] for r in rows], dtype=float),
        facility_ids=ids,
    )
    return visits, violations, inventory


# ----------------------------------------------------------------------------- statistics


def ols_clustered(
    y: np.ndarray, x: np.ndarray, clusters: np.ndarray, absorbed: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """OLS coefficients and CR1 cluster-robust standard errors.

    ``absorbed`` counts parameters removed before the call (none here: within-facility estimates nest the facility
    effects in the clusters, so they do not enter the small-sample factor).
    """
    xtx_inv = np.linalg.pinv(x.T @ x)
    beta = xtx_inv @ (x.T @ y)
    residual = y - x @ beta
    order = np.argsort(clusters, kind="stable")
    sorted_clusters = clusters[order]
    starts = np.flatnonzero(np.r_[True, sorted_clusters[1:] != sorted_clusters[:-1]])
    scores = np.add.reduceat(x[order] * residual[order, None], starts, axis=0)
    groups, n, k = len(starts), len(y), x.shape[1] + absorbed
    factor = groups / (groups - 1) * (n - 1) / (n - k) if groups > 1 and n > k else 1.0
    covariance = factor * xtx_inv @ (scores.T @ scores) @ xtx_inv
    return beta, np.sqrt(np.clip(np.diag(covariance), 0, None))


def demean(values: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Subtract each group's mean (columns of a 2-D array, or a vector)."""
    sums = np.zeros((groups.max() + 1,) + values.shape[1:])
    np.add.at(sums, groups, values)
    counts = np.bincount(groups, minlength=len(sums)).astype(float)
    means = sums / np.maximum(counts, 1).reshape((-1,) + (1,) * (values.ndim - 1))
    return values - means[groups]


def interval(estimate: float, error: float) -> dict:
    return {"estimate": estimate, "se": error, "low": estimate - 1.96 * error, "high": estimate + 1.96 * error}


def percentile_interval(samples: np.ndarray) -> tuple[float, float]:
    finite = samples[np.isfinite(samples)]
    if not len(finite):
        return float("nan"), float("nan")
    return float(np.quantile(finite, 0.025)), float(np.quantile(finite, 0.975))


# ----------------------------------------------------------------------------- measures


def type_groups(visits: Visits, inventory: dict[str, str], mask: np.ndarray, minimum: int) -> np.ndarray:
    """Facility type per visit from the release's inventory; small types pool into OTHER_TYPES."""
    names = np.array([inventory.get(f, "NOT_IN_INVENTORY") for f in visits.facility_ids], dtype=object)
    per_visit = names[visits.facility]
    sizes = {name: len(np.unique(visits.facility[mask & (per_visit == name)])) for name in set(per_visit[mask])}
    small = {name for name, size in sizes.items() if size < minimum}
    return np.array(["OTHER_TYPES" if name in small else name for name in per_visit], dtype=object)


def annual_rows(
    protocol: AnalysisProtocol, visits: Visits, facilities: np.ndarray | None, population: str
) -> list[dict]:
    """Score measures per year for routine visits (and follow-ups) of the population's facilities."""
    keep = np.ones(len(visits.score), dtype=bool) if facilities is None else np.isin(visits.facility, facilities)
    routine = np.isin(visits.kind, protocol.routine_types) & keep
    follow = np.isin(visits.kind, protocol.follow_up_types) & keep
    out = []
    for year in range(protocol.first_year, protocol.last_year + 1):
        mask = routine & (visits.year == year)
        scores = visits.score[mask]
        row = {"population": population, "year": year, "routine_visits": int(mask.sum())}
        if len(scores):
            per_facility = np.bincount(visits.facility[mask], weights=scores)
            counts = np.bincount(visits.facility[mask])
            inspected = counts > 0
            quantiles = np.quantile(scores, protocol.quantiles)
            row |= {
                "facilities": int(inspected.sum()),
                "mean_visit_weighted": float(scores.mean()),
                "mean_facility_weighted": float((per_facility[inspected] / counts[inspected]).mean()),
                **{f"q{int(round(q * 100))}": float(v) for q, v in zip(protocol.quantiles, quantiles, strict=True)},
                "share_below": float((scores < protocol.threshold_below).mean()),
                "share_low": float((scores < protocol.low_threshold).mean()),
                "zero_scores": int((scores == 0).sum()),
            }
        else:
            row["facilities"] = 0
        follow_scores = visits.score[follow & (visits.year == year)]
        row["follow_up_visits"] = int(len(follow_scores))
        row["mean_follow_up"] = float(follow_scores.mean()) if len(follow_scores) else None
        out.append(row)
    return out


def panel_facilities(protocol: AnalysisProtocol, visits: Visits) -> np.ndarray:
    routine = np.isin(visits.kind, protocol.routine_types)
    start = np.unique(visits.facility[routine & (visits.year == protocol.panel_start)])
    end = np.unique(visits.facility[routine & (visits.year == protocol.panel_end)])
    return np.intersect1d(start, end)


def endpoint_change(protocol: AnalysisProtocol, visits: Visits, facilities: np.ndarray | None, seed: int) -> dict:
    """Visit-weighted mean score in the panel end year minus the start year, with a facility-cluster bootstrap."""
    routine = np.isin(visits.kind, protocol.routine_types)
    if facilities is not None:
        routine &= np.isin(visits.facility, facilities)
    size = int(visits.facility.max()) + 1 if len(visits.facility) else 0
    sums, counts = [], []
    for year in (protocol.panel_start, protocol.panel_end):
        mask = routine & (visits.year == year)
        sums.append(np.bincount(visits.facility[mask], weights=visits.score[mask], minlength=size))
        counts.append(np.bincount(visits.facility[mask], minlength=size).astype(float))
    members = np.flatnonzero((counts[0] + counts[1]) > 0)
    if not len(members) or not counts[0].sum() or not counts[1].sum():
        return {"facilities": int(len(members)), "estimate": None}
    s0, s1, c0, c1 = sums[0][members], sums[1][members], counts[0][members], counts[1][members]
    estimate = s1.sum() / c1.sum() - s0.sum() / c0.sum()
    rng = np.random.default_rng(seed)
    draws = np.empty(protocol.bootstrap_replicates)
    for b in range(protocol.bootstrap_replicates):
        weight = np.bincount(rng.integers(0, len(members), len(members)), minlength=len(members))
        with np.errstate(invalid="ignore", divide="ignore"):
            draws[b] = (weight @ s1) / (weight @ c1) - (weight @ s0) / (weight @ c0)
    low, high = percentile_interval(draws)
    return {
        "facilities": int(len(members)),
        "start_mean": float(s0.sum() / c0.sum()),
        "end_mean": float(s1.sum() / c1.sum()),
        "start_visits": int(c0.sum()),
        "end_visits": int(c1.sum()),
        "estimate": float(estimate),
        "low": low,
        "high": high,
    }


def trend_models(protocol: AnalysisProtocol, visits: Visits, inventory: dict[str, str]) -> dict:
    """Score per year: unadjusted, with season and facility-type controls, and within facility (CR1 by facility)."""
    mask = np.isin(visits.kind, protocol.routine_types) & (visits.year >= protocol.first_year)
    mask &= visits.year <= protocol.last_year
    y = visits.score[mask]
    centre = (protocol.first_year + protocol.last_year) / 2
    year = (visits.year[mask] - centre).astype(float)
    months = np.stack([(visits.month[mask] == m).astype(float) for m in range(2, 13)], axis=1)
    types = type_groups(visits, inventory, mask, protocol.small_group_facilities)[mask]
    levels = sorted(set(types))
    reference = max(levels, key=lambda name: (int((types == name).sum()), name))
    dummies = [(types == name).astype(float) for name in levels if name != reference]
    clusters = visits.facility[mask]
    ones = np.ones(len(y))
    results = {"rows": int(len(y)), "facilities": int(len(np.unique(clusters))), "type_reference": reference}
    beta, error = ols_clustered(y, np.column_stack([ones, year]), clusters)
    results["unadjusted"] = interval(float(beta[1]), float(error[1]))
    design = np.column_stack([ones, year, months, *dummies]) if dummies else np.column_stack([ones, year, months])
    beta, error = ols_clustered(y, design, clusters)
    results["adjusted"] = interval(float(beta[1]), float(error[1]))
    within = np.column_stack([year, months])
    beta, error = ols_clustered(demean(y, clusters), demean(within, clusters), clusters)
    results["within_facility"] = interval(float(beta[0]), float(error[0]))
    return results


def sequential(protocol: AnalysisProtocol, visits: Visits) -> dict:
    """Consecutive routine scores within a facility, and follow-up visits after a routine visit."""
    routine = np.isin(visits.kind, protocol.routine_types)
    in_years = (visits.year >= protocol.first_year) & (visits.year <= protocol.last_year)
    idx = np.flatnonzero(routine & in_years)  # visits are sorted by facility, then date
    same = visits.facility[idx[1:]] == visits.facility[idx[:-1]]
    prev, nxt, owner = visits.score[idx[:-1]][same], visits.score[idx[1:]][same], visits.facility[idx[1:]][same]
    result: dict = {"pairs": int(len(prev))}
    if len(prev) > 2:
        codes, owner = np.unique(owner, return_inverse=True)
        stats = np.stack(
            [
                np.bincount(owner, weights=w, minlength=len(codes))
                for w in (np.ones_like(prev), prev, nxt, prev * prev, nxt * nxt, prev * nxt)
            ]
        )

        def correlation(weight: np.ndarray) -> float:
            n, sx, sy, sxx, syy, sxy = stats @ weight
            cov, vx, vy = sxy - sx * sy / n, sxx - sx * sx / n, syy - sy * sy / n
            return float(cov / np.sqrt(vx * vy)) if vx > 0 and vy > 0 else float("nan")

        rng = np.random.default_rng(protocol.bootstrap_seed + 1)
        draws = np.array(
            [
                correlation(np.bincount(rng.integers(0, len(codes), len(codes)), minlength=len(codes)).astype(float))
                for _ in range(protocol.bootstrap_replicates)
            ]
        )
        low, high = percentile_interval(draws)
        result |= {
            "lag1_correlation": correlation(np.ones(len(codes))),
            "low": low,
            "high": high,
            "mean_change": float((nxt - prev).mean()),
        }
    window = np.timedelta64(protocol.follow_up_window_days, "D")
    follow = np.isin(visits.kind, protocol.follow_up_types)
    bands = {
        "below_low": (0.0, protocol.low_threshold),
        "low_to_threshold": (protocol.low_threshold, protocol.threshold_below),
        "at_or_above_threshold": (protocol.threshold_below, 1000.0),
    }
    followed = {name: [0, 0] for name in bands}
    follow_days = {}
    for facility, day in zip(visits.facility[follow], visits.day[follow], strict=True):
        follow_days.setdefault(int(facility), []).append(day)
    for position in idx:
        days = follow_days.get(int(visits.facility[position]))
        score = visits.score[position]
        name = next(n for n, (lo, hi) in bands.items() if lo <= score < hi)
        followed[name][1] += 1
        if days and any(visits.day[position] < d <= visits.day[position] + window for d in days):
            followed[name][0] += 1
    result["follow_up_within_window"] = {
        name: {"routine_visits": total, "followed": hits, "share": hits / total if total else None}
        for name, (hits, total) in followed.items()
    }
    return result


def seasonality(protocol: AnalysisProtocol, visits: Visits) -> list[dict]:
    routine = np.isin(visits.kind, protocol.routine_types)
    routine &= (visits.year >= protocol.first_year) & (visits.year <= protocol.last_year)
    years = protocol.last_year - protocol.first_year + 1
    rows = []
    for month in range(1, 13):
        mask = routine & (visits.month == month)
        rows.append(
            {
                "month": month,
                "visits_per_year": float(mask.sum() / years),
                "mean_score": float(visits.score[mask].mean()) if mask.any() else None,
            }
        )
    return rows


def empty_year() -> dict:
    return {"rows": 0, "known": 0, "facilities": set(), "before_switch": 0, "listed_rows": 0}


def violation_rows(protocol: AnalysisProtocol, visits: Visits, violations: list[tuple], inventory: dict) -> list[dict]:
    """Violation measures per year, the form split, and the withdrawn-records diagnostic."""
    with_records = {row[0] for row in violations}
    has_records = np.array([f in with_records for f in visits.facility_ids])[visits.facility]
    listed = np.array([f in inventory for f in visits.facility_ids])[visits.facility]
    routine = np.isin(visits.kind, protocol.routine_types)
    per_year: dict[int, dict] = {}
    for facility, year, day, known in violations:
        entry = per_year.setdefault(year, empty_year())
        entry["rows"] += 1
        entry["listed_rows"] += int(facility in inventory)
        entry["known"] += int(bool(known))
        entry["facilities"].add(facility)
        entry["before_switch"] += int(day < protocol.form_switch)
    out = []
    for year in range(protocol.first_year, protocol.last_year + 1):
        entry = per_year.get(year, empty_year())
        scored = int((visits.year == year).sum())
        listed_scored = int(((visits.year == year) & listed).sum())
        deducted = routine & (visits.year == year) & (visits.score < 100)
        routine_year = routine & (visits.year == year)
        out.append(
            {
                "year": year,
                "violation_rows": entry["rows"],
                "violations_per_visit": entry["rows"] / scored if scored else None,
                "listed_visits": listed_scored,
                "violations_per_listed_visit": entry["listed_rows"] / listed_scored if listed_scored else None,
                "rows_of_unlisted_facilities": entry["rows"] - entry["listed_rows"],
                "known_code_share": entry["known"] / entry["rows"] if entry["rows"] else None,
                "facilities_with_violations": len(entry["facilities"]),
                "rows_54_item_form": entry["before_switch"],
                "rows_56_item_form": entry["rows"] - entry["before_switch"],
                "deducted_visits": int(deducted.sum()),
                "deducted_without_records": float((deducted & ~has_records).sum() / deducted.sum())
                if deducted.any()
                else None,
                "visits_not_listed": float((routine_year & ~listed).sum() / routine_year.sum())
                if routine_year.any()
                else None,
            }
        )
    return out


def coverage(protocol: AnalysisProtocol, visits: Visits, inventory: dict[str, str]) -> dict:
    routine = np.isin(visits.kind, protocol.routine_types)
    months = {}
    for year in range(protocol.first_year, protocol.last_year + 1):
        for month in range(1, 13):
            months[f"{year}-{month:02d}"] = int((routine & (visits.year == year) & (visits.month == month)).sum())
    median = float(np.median(list(months.values())))
    low = {month: count for month, count in months.items() if count < 0.5 * median}
    recent = routine & (visits.year >= protocol.last_year - 1) & (visits.year <= protocol.last_year)
    inspected = {visits.facility_ids[code] for code in np.unique(visits.facility[recent])}
    by_type: dict[str, list[int]] = {}
    for facility, kind in inventory.items():
        entry = by_type.setdefault(kind, [0, 0])
        entry[0] += 1
        entry[1] += int(facility in inspected)
    uninspected = sum(total - seen for total, seen in by_type.values())
    return {
        "median_routine_visits_per_month": median,
        "low_months": low,
        "inventory_facilities": len(inventory),
        "inventory_without_recent_inspection": uninspected,
        "inventory_by_type": [
            {"facility_type": kind, "facilities": total, "inspected_in_last_two_years": seen}
            for kind, (total, seen) in sorted(by_type.items(), key=lambda item: -item[1][0])
        ],
    }


def reference_comparison(protocol: AnalysisProtocol, visits: Visits) -> dict:
    """The 2024-2025 slice against the earlier prototype's frozen exports (monthly visits, score distribution)."""
    folder = protocol.reference_exports
    if folder is None or not (folder / "manifest.json").is_file():
        return {"available": False, "reason": "reference exports not found next to the protocol"}
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    expected = {t["file"]: t["sha256"] for t in manifest.get("tables", [])}
    files = {}
    for name in ("monthly_visits.csv", "score_distribution.csv"):
        data = (folder / name).read_bytes() if (folder / name).is_file() else b""
        if hashlib.sha256(data).hexdigest() != expected.get(name):
            return {"available": False, "reason": f"{name} does not match the reference manifest"}
        files[name] = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
    months = []
    for row in files["monthly_visits.csv"]:
        month = row["month"][:7]
        mask = visits.day.astype("datetime64[M]") == np.datetime64(month, "M")
        ours = int(mask.sum())
        mean = float(visits.score[mask].mean()) if ours else None
        months.append(
            {
                "month": month,
                "archive_visits": int(row["inspection_visits"]),
                "release_visits": ours,
                "archive_mean": float(row["average_score"]),
                "release_mean": mean,
            }
        )
    slice_mask = (visits.year >= 2024) & (visits.year <= 2025)
    ours = np.round(visits.score[slice_mask], 2)
    distribution = {
        round(float(row["score"]), 2): int(row["inspection_visits"]) for row in files["score_distribution.csv"]
    }
    values, counts = np.unique(ours, return_counts=True)
    mine = {round(float(v), 2): int(c) for v, c in zip(values, counts, strict=True)}
    archive_total = sum(distribution.values())
    below = sum(c for v, c in distribution.items() if v < protocol.threshold_below)
    return {
        "available": True,
        "months": months,
        "months_matching": sum(
            m["archive_visits"] == m["release_visits"]
            and m["release_mean"] is not None
            and abs(m["archive_mean"] - m["release_mean"]) < 5e-5
            for m in months
        ),
        "archive_visits": archive_total,
        "release_visits": int(slice_mask.sum()),
        "distribution_matching": distribution == mine,
        "archive_share_below": below / archive_total if archive_total else None,
        "release_share_below": float((visits.score[slice_mask] < protocol.threshold_below).mean())
        if slice_mask.any()
        else None,
    }


# ----------------------------------------------------------------------------- report


def fmt(value, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "–"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{value:,.{digits}f}"


def pct(value) -> str:
    return "–" if value is None else f"{value * 100:.1f}%"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def render_report(results: dict) -> str:
    p = results["protocol"]
    latest = [r for r in results["annual"] if r["population"] == "latest"]
    panel = results["stable_panel"]
    trend = results["trend"]
    seq = results["sequential"]
    viol = results["violations"]
    cov = results["coverage"]
    arc = results["reference"]
    parts = [
        f"# Historical analysis: {p['protocol_id']}",
        "",
        f"Data release `{results['data_release_id']}`, protocol `{p['protocol_id']}` (SHA-256 `{p['sha256'][:12]}`), "
        f"run at {results['analysed_at_utc']}. Status: **{p['status']}**. The protocol was written after the data were "
        "explored, so these results describe and generate hypotheses; they do not confirm them.",
        "",
        "Populations: `latest` is every facility in the release; `stable_panel` keeps the facilities with a scored "
        f"routine visit in both {p['panel_start']} and {p['panel_end']}. `observed_history` and `high_coverage` equal "
        "`latest` until several months of captures exist. Scores are routine visits unless a line says otherwise.",
        "",
        "## Routine scores by year (latest)",
        "",
        table(
            [
                "Year",
                "Visits",
                "Facilities",
                "Mean",
                "Facility mean",
                "Median",
                "10th pct",
                "Below 96",
                "Below 90",
                "Zeros",
                "Follow-ups",
            ],
            [
                [
                    str(r["year"]),
                    fmt(r["routine_visits"]),
                    fmt(r["facilities"]),
                    fmt(r.get("mean_visit_weighted")),
                    fmt(r.get("mean_facility_weighted")),
                    fmt(r.get("q50"), 1),
                    fmt(r.get("q10"), 1),
                    pct(r.get("share_below")),
                    pct(r.get("share_low")),
                    fmt(r.get("zero_scores", 0)),
                    fmt(r["follow_up_visits"]),
                ]
                for r in latest
            ],
        ),
        "",
        "## Trend",
        "",
        f"Routine scores from {p['first_year']} to {p['last_year']}: {fmt(trend['rows'])} visits at "
        f"{fmt(trend['facilities'])} facilities. Points per year, with 95% intervals clustered by facility (CR1):",
        "",
        table(
            ["Model", "Points per year", "95% interval"],
            [
                [name, fmt(trend[key]["estimate"], 3), f"{fmt(trend[key]['low'], 3)} to {fmt(trend[key]['high'], 3)}"]
                for name, key in (
                    ("Unadjusted", "unadjusted"),
                    ("Calendar month and facility type", "adjusted"),
                    ("Within facility, with calendar month", "within_facility"),
                )
            ],
        ),
        "",
        f"Facility types come from the release's latest inventory (reference: {trend['type_reference']}); types with "
        f"fewer than {p['small_group_facilities']} facilities are pooled.",
        "",
        f"## Stable panel, {p['panel_start']} to {p['panel_end']}",
        "",
        table(
            [
                "Population",
                "Facilities",
                f"Mean {p['panel_start']}",
                f"Mean {p['panel_end']}",
                "Change",
                "95% interval",
            ],
            [
                [
                    name,
                    fmt(block["facilities"]),
                    fmt(block.get("start_mean")),
                    fmt(block.get("end_mean")),
                    fmt(block.get("estimate")),
                    f"{fmt(block.get('low'))} to {fmt(block.get('high'))}",
                ]
                for name, block in (("latest", panel["latest_change"]), ("stable_panel", panel["panel_change"]))
            ],
        ),
        "",
        "Intervals are percentile intervals from a facility-cluster bootstrap "
        f"({p['bootstrap_replicates']} replicates).",
        "",
        "## Violations",
        "",
        f"{fmt(sum(r['rows_of_unlisted_facilities'] for r in viol))} of "
        f"{fmt(sum(r['violation_rows'] for r in viol))} violation rows dated {p['first_year']}–{p['last_year']} belong "
        "to facilities missing from the latest inventory, while the inspection feed keeps the visits of facilities "
        "that have left it. Violations per visit therefore compares across years only over listed facilities "
        "(per listed visit); over every visit it falls short in early years, because the violations of facilities "
        "that later closed are gone.",
        "",
        table(
            [
                "Year",
                "Rows",
                "Per listed visit",
                "Per visit (all)",
                "Known code",
                "Facilities",
                "54-item form",
                "56-item form",
                "Deducted visits",
                "…with no violation records",
                "Visits not in inventory",
            ],
            [
                [
                    str(r["year"]),
                    fmt(r["violation_rows"]),
                    fmt(r["violations_per_listed_visit"]),
                    fmt(r["violations_per_visit"]),
                    pct(r["known_code_share"]),
                    fmt(r["facilities_with_violations"]),
                    fmt(r["rows_54_item_form"]),
                    fmt(r["rows_56_item_form"]),
                    fmt(r["deducted_visits"]),
                    pct(r["deducted_without_records"]),
                    pct(r["visits_not_listed"]),
                ]
                for r in viol
            ],
        ),
        "",
        "A routine visit that scored below 100 lost points for at least one violation. When its facility has no "
        "violation row anywhere in the release, those records are missing from the violations feed. "
        "Item numbers changed meaning on "
        f"{p['form_switch']} (CONTRACTS section 5), so item-level comparisons stay within one form.",
        "",
        "## Season and repeat visits",
        "",
        table(
            ["Month", "Visits per year", "Mean score"],
            [[str(r["month"]), fmt(r["visits_per_year"], 0), fmt(r["mean_score"])] for r in results["seasonality"]],
        ),
        "",
        f"Consecutive routine scores at the same facility: {fmt(seq['pairs'])} pairs, correlation "
        f"{fmt(seq.get('lag1_correlation'), 3)} (95% interval {fmt(seq.get('low'), 3)} to {fmt(seq.get('high'), 3)}), "
        f"mean change {fmt(seq.get('mean_change'), 3)} points.",
        "",
        table(
            ["Routine score", "Routine visits", f"Follow-up within {p['follow_up_window_days']} days", "Share"],
            [
                [name.replace("_", " "), fmt(block["routine_visits"]), fmt(block["followed"]), pct(block["share"])]
                for name, block in seq["follow_up_within_window"].items()
            ],
        ),
        "",
        "## Coverage",
        "",
        f"Median routine visits per month: {fmt(cov['median_routine_visits_per_month'], 0)}. Months below half of it: "
        + (", ".join(f"{m} ({c})" for m, c in cov["low_months"].items()) or "none")
        + ".",
        "",
        f"{fmt(cov['inventory_without_recent_inspection'])} of {fmt(cov['inventory_facilities'])} facilities in the "
        f"latest inventory had no scored routine visit in {p['last_year'] - 1}–{p['last_year']}:",
        "",
        table(
            ["Facility type", "Facilities", "Inspected in the last two years"],
            [
                [r["facility_type"], fmt(r["facilities"]), fmt(r["inspected_in_last_two_years"])]
                for r in cov["inventory_by_type"]
            ],
        ),
        "",
        "## Comparison with the earlier prototype",
        "",
    ]
    if arc["available"]:
        parts += [
            f"2024–2025, every visit type: {fmt(arc['release_visits'])} visits in this release against "
            f"{fmt(arc['archive_visits'])} in the earlier prototype's frozen exports; {arc['months_matching']} of "
            f"{len(arc['months'])} months match in visits and mean score; the score distribution "
            f"{'matches exactly' if arc['distribution_matching'] else 'differs'}; share below 96: "
            f"{pct(arc['release_share_below'])} against {pct(arc['archive_share_below'])}.",
            "",
        ]
    else:
        parts += [f"Not run: {arc['reason']}.", ""]
    parts += [
        "## Limits",
        "",
        "- One capture: the feeds hold only what the county publishes today. Facilities that closed can lose records, "
        "and the history before the first capture cannot show what was withdrawn.",
        "- Facility types and places come from today's inventory, not from the time of each visit.",
        "- Associations only; no estimate here is causal.",
        "",
    ]
    return "\n".join(parts)


# ----------------------------------------------------------------------------- command


def write_table(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    header = list(dict.fromkeys(key for row in rows for key in row))
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def analyse(protocol: AnalysisProtocol, folder: Path, release_id: str, now: str) -> dict:
    visits, violations, inventory = load_release(folder)
    if not len(visits.score):
        raise usage("the release has no scored visits to analyse", "NO_SCORED_VISITS")
    members = panel_facilities(protocol, visits)
    return {
        "data_release_id": release_id,
        "analysed_at_utc": now,
        "protocol": {
            "protocol_id": protocol.protocol_id,
            "sha256": protocol.sha256,
            "status": protocol.status,
            "first_year": protocol.first_year,
            "last_year": protocol.last_year,
            "panel_start": protocol.panel_start,
            "panel_end": protocol.panel_end,
            "small_group_facilities": protocol.small_group_facilities,
            "bootstrap_replicates": protocol.bootstrap_replicates,
            "follow_up_window_days": protocol.follow_up_window_days,
            "form_switch": protocol.form_switch.isoformat(),
        },
        "registry": {name: {"unit": unit, "definition": text} for name, (unit, text) in REGISTRY.items()},
        "populations": {
            "latest": int(len(np.unique(visits.facility))),
            "stable_panel": int(len(members)),
            "observed_history": "equals latest (one capture)",
            "high_coverage": "equals latest (one capture)",
        },
        "annual": annual_rows(protocol, visits, None, "latest")
        + annual_rows(protocol, visits, members, "stable_panel"),
        "stable_panel": {
            "latest_change": endpoint_change(protocol, visits, None, protocol.bootstrap_seed),
            "panel_change": endpoint_change(protocol, visits, members, protocol.bootstrap_seed),
        },
        "trend": trend_models(protocol, visits, inventory),
        "sequential": sequential(protocol, visits),
        "seasonality": seasonality(protocol, visits),
        "violations": violation_rows(protocol, visits, violations, inventory),
        "coverage": coverage(protocol, visits, inventory),
        "reference": reference_comparison(protocol, visits),
    }


def analysis_command(session, protocol_path: str, release: str | None) -> int:
    ws = session.ws
    protocol = load_analysis_protocol(protocol_path)
    if release:
        check_release_id(release)
    release_id = release or ws.current_release_id()
    if not release_id or not ws.release_dir(release_id).is_dir():
        raise usage(f"no private release {release_id or '(none yet)'}; run the worker first", "NO_RELEASE")
    target = ws.private / "analysis" / protocol.protocol_id / release_id
    previous = target / "results.json"
    if previous.is_file() and json.loads(previous.read_text(encoding="utf-8"))["protocol"]["sha256"] == protocol.sha256:
        print(f"analysis: {protocol.protocol_id} on {release_id} already exists: {target / 'report.md'}")
        session.receipt["data_release_id"] = release_id
        return 0
    results = analyse(protocol, ws.release_dir(release_id), release_id, utc_text(session.clock))
    work = target.parent / f".build-{uuid.uuid4().hex}"
    (work / "tables").mkdir(parents=True)
    write_json_atomic(work / "results.json", results)
    for name, rows in (
        ("annual", results["annual"]),
        ("violations", results["violations"]),
        ("seasonality", results["seasonality"]),
        ("trend", [{"model": k, **v} for k, v in results["trend"].items() if isinstance(v, dict)]),
        ("reference_months", results["reference"].get("months", [])),
    ):
        write_table(work / "tables" / f"{name}.csv", rows)
    (work / "report.md").write_text(render_report(results), encoding="utf-8")
    if target.exists():
        shutil.rmtree(target)
    work.rename(target)
    session.receipt["data_release_id"] = release_id
    print(f"analysis: wrote {target / 'report.md'}")
    return 0
