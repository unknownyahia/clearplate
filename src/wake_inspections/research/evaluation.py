"""Development splits, comparator and candidate selection, calibration and metrics (design section 9)."""

from __future__ import annotations

import math
from datetime import date

import numpy as np

from ..util import local_midnight_utc, parse_utc, round6
from .models import CANDIDATES, COMPARATORS, Model, fit_sigmoid_calibration, logit, with_calibration

EVAL_BLOCK = 3  # origins per evaluation block
MIN_TRAIN_ORIGINS = 6
SIMPLICITY = ["prevalence", "last_score", "trailing_mean"]


# ----------------------------------------------------------------------------- metrics


def brier(p: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def brier_skill(p_candidate, p_baseline, y) -> float | None:
    reference = brier(p_baseline, y)
    return None if reference == 0 else 1 - brier(p_candidate, y) / reference


def first_per_visit(rows: list[dict]) -> list[dict]:
    """One row per target visit: the earliest eligible origin that forecast it."""
    first: dict[str, dict] = {}
    for row in sorted(rows, key=lambda r: (r["origin_date"], r["facility_id"])):
        first.setdefault(row["target_visit_key"], row)
    return list(first.values())


def compare_group(rows: list[dict]) -> dict:
    """The --compare evaluation group: facility-month and unique-visit skill and the calibration gap."""

    def arrays(items):
        return (
            np.array([r["p_candidate"] for r in items]),
            np.array([r["p_baseline"] for r in items]),
            np.array([r["y"] for r in items], dtype=float),
        )

    pc, pb, y = arrays(rows)
    unique = first_per_visit(rows)
    uc, ub, uy = arrays(unique)
    return {
        "facility_months": len(rows),
        "distinct_visits": len(unique),
        "distinct_facilities": len({r["facility_id"] for r in rows}),
        "facility_month_skill": round6(brier_skill(pc, pb, y)),
        "unique_visit_skill": round6(brier_skill(uc, ub, uy)),
        "calibration_gap": round6(float(pc.mean() - y.mean())),
    }


def cluster_bootstrap(facilities: list[str], p_candidate, p_baseline, y, replicates: int, seed: int) -> dict:
    """Paired facility-cluster bootstrap of Brier skill and calibration gap (2.5th and 97.5th percentiles)."""
    names = sorted(set(facilities))
    index = {name: i for i, name in enumerate(names)}
    cluster = np.array([index[f] for f in facilities])
    k = len(names)
    loss_c = np.bincount(cluster, weights=(np.asarray(p_candidate) - y) ** 2, minlength=k)
    loss_b = np.bincount(cluster, weights=(np.asarray(p_baseline) - y) ** 2, minlength=k)
    sum_p = np.bincount(cluster, weights=np.asarray(p_candidate), minlength=k)
    sum_y = np.bincount(cluster, weights=np.asarray(y, float), minlength=k)
    count = np.bincount(cluster, minlength=k).astype(float)
    rng = np.random.default_rng(seed)
    skills, gaps = [], []
    for _ in range(replicates):
        weights = np.bincount(rng.integers(0, k, size=k), minlength=k).astype(float)
        reference = weights @ loss_b
        if reference > 0:
            skills.append(1 - (weights @ loss_c) / reference)
        total = weights @ count
        gaps.append((weights @ sum_p - weights @ sum_y) / total)

    def interval(values):
        if not values:
            return None, None
        return float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))

    skill_low, skill_high = interval(skills)
    gap_low, gap_high = interval(gaps)
    return {
        "brier_skill_low": round6(skill_low),
        "brier_skill_high": round6(skill_high),
        "calibration_gap_low": round6(gap_low),
        "calibration_gap_high": round6(gap_high),
        "replicates": replicates,
        "seed": seed,
        "clusters": k,
        "method": "facility-cluster percentile",
    }


def calibration_slope(p, y, clip: float) -> float | None:
    p = np.asarray(p, float)
    if len(set(np.round(p, 12).tolist())) < 2 or len(set(np.asarray(y).tolist())) < 2:
        return None
    from .models import fit_logistic

    coef, _ = fit_logistic(logit(p, clip)[:, None], np.asarray(y, float), c=1e6)
    return float(coef[0]) if math.isfinite(coef[0]) and abs(coef[0]) < 1e6 else None


def average_precision(p, y) -> float | None:
    y = np.asarray(y, int)
    positives = int(y.sum())
    if positives == 0:
        return None
    order = np.lexsort((np.arange(len(p)), -np.asarray(p)))
    hits = y[order]
    precision_at = np.cumsum(hits) / np.arange(1, len(hits) + 1)
    return float((precision_at * hits).sum() / positives)


def threshold_metrics(p, y, threshold: float) -> dict:
    y = np.asarray(y, int)
    predicted = (np.asarray(p) >= threshold).astype(int)
    tp = int(((predicted == 1) & (y == 1)).sum())
    fp = int(((predicted == 1) & (y == 0)).sum())
    fn = int(((predicted == 0) & (y == 1)).sum())
    tn = int(((predicted == 0) & (y == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    specificity = tn / (tn + fp) if tn + fp else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    balanced = (recall + specificity) / 2 if recall is not None and specificity is not None else None
    return {
        "threshold": round6(threshold),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round6(precision),
        "recall": round6(recall),
        "f1": round6(f1),
        "balanced_accuracy": round6(balanced),
    }


def calibration_bins(p, y, bins: int = 10) -> list[dict]:
    p, y = np.asarray(p, float), np.asarray(y, float)
    out = []
    for b in range(bins):
        low, high = b / bins, (b + 1) / bins
        mask = (p >= low) & ((p < high) if b < bins - 1 else (p <= high))
        if mask.any():
            out.append(
                {
                    "bin_low": low,
                    "bin_high": high,
                    "count": int(mask.sum()),
                    "mean_probability": round6(float(p[mask].mean())),
                    "observed_rate": round6(float(y[mask].mean())),
                }
            )
    return out


def capacity_metrics(rows: list[dict], p, fraction: float) -> dict:
    """Simulated record review: per origin, the top ceil(fraction x scored) records by probability."""
    p = np.asarray(p, float)
    selected = confirmed = positives = 0
    for origin in sorted({r["origin_date"] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r["origin_date"] == origin]
        k = math.ceil(fraction * len(idx))
        ranked = sorted(idx, key=lambda i: (-p[i], rows[i]["facility_id"]))[:k]
        selected += len(ranked)
        confirmed += sum(rows[i]["y"] for i in ranked)
        positives += sum(rows[i]["y"] for i in idx)
    return {
        "fraction": fraction,
        "selected": selected,
        "confirmed": int(confirmed),
        "precision": round6(confirmed / selected) if selected else None,
        "recall": round6(confirmed / positives) if positives else None,
    }


def metric_block(rows: list[dict], p_candidate, p_baseline, protocol, threshold: float) -> dict:
    y = np.array([r["y"] for r in rows], dtype=float)
    pc, pb = np.asarray(p_candidate, float), np.asarray(p_baseline, float)
    facilities = [r["facility_id"] for r in rows]
    unique = first_per_visit(
        [{**r, "p_candidate": float(c), "p_baseline": float(b)} for r, c, b in zip(rows, pc, pb, strict=True)]
    )
    uy = np.array([r["y"] for r in unique], dtype=float)
    uc = np.array([r["p_candidate"] for r in unique])
    ub = np.array([r["p_baseline"] for r in unique])
    block = {
        "rows": len(rows),
        "facilities": len(set(facilities)),
        "unique_visits": len(unique),
        "positives": int(y.sum()),
        "unique_positives": int(uy.sum()),
        "unique_negatives": int(len(uy) - uy.sum()),
        "prevalence": round6(float(y.mean())) if len(y) else None,
        "brier_candidate": round6(brier(pc, y)),
        "brier_baseline": round6(brier(pb, y)),
        "brier_skill": round6(brier_skill(pc, pb, y)),
        "unique_visit_brier_skill": round6(brier_skill(uc, ub, uy)) if len(uy) else None,
        "calibration_gap": round6(float(pc.mean() - y.mean())),
        "calibration_slope": round6(calibration_slope(pc, y, protocol.logit_clip)),
        "average_precision": round6(average_precision(pc, y)),
        "threshold_metrics": threshold_metrics(pc, y, threshold),
        "calibration_bins": calibration_bins(pc, y),
        "capacity": capacity_metrics(rows, pc, protocol.review_capacity_fraction),
    }
    block.update(cluster_bootstrap(facilities, pc, pb, y, protocol.bootstrap_replicates, protocol.bootstrap_seed))
    return block


# ----------------------------------------------------------------------------- splits


def make_splits(rows: list[dict]) -> dict:
    """Rolling folds: fit_date is the first evaluation origin; training and calibration rows need their
    evidence cutoff on or before fit_date at local midnight. The last block is the held-back test block."""
    origins = sorted({r["origin_date"] for r in rows})
    cutoffs: dict[str, str] = {}
    for r in rows:
        cutoffs[r["origin_date"]] = max(cutoffs.get(r["origin_date"], ""), r["evidence_cutoff_utc"])
    blocks = [origins[i : i + EVAL_BLOCK] for i in range(0, len(origins), EVAL_BLOCK)]
    folds, test = [], []
    usable = []
    for block in blocks:
        fit_date = date.fromisoformat(block[0])
        limit = local_midnight_utc(fit_date)
        train = [o for o in origins if o < block[0] and parse_utc(cutoffs[o]) <= limit]
        if len(train) >= MIN_TRAIN_ORIGINS:
            usable.append((block, train))
    if len(usable) >= 2:
        test = usable[-1][0]
        usable = usable[:-1]
    for number, (block, train) in enumerate(usable, 1):
        calibration = train[-max(1, len(train) // 4) :]
        folds.append(
            {
                "fold": number,
                "fit_date": block[0],
                "train_origins": [o for o in train if o not in calibration],
                "calibration_origins": calibration,
                "eval_origins": block,
            }
        )
    return {"folds": folds, "test_origins": test}


def _rows_for(rows: list[dict], origins: list[str], exclude_visits: set[str] = frozenset()) -> list[dict]:
    wanted = set(origins)
    return [r for r in rows if r["origin_date"] in wanted and r["target_visit_key"] not in exclude_visits]


def evaluate(rows: list[dict], protocol) -> dict:
    """Fit comparators and candidates on each development fold, select them, then score the test block."""
    splits = make_splits(rows)
    if not splits["folds"]:
        return {
            "status": "INSUFFICIENT_DATA",
            "splits": splits,
            "rows": len(rows),
            "origins": len({r["origin_date"] for r in rows}),
            "message": f"need at least {MIN_TRAIN_ORIGINS} matured training origins before an evaluation block",
        }
    oof = {
        name: [] for name in list(COMPARATORS) + [f"{c}|{cal}" for c in CANDIDATES for cal in ("identity", "sigmoid")]
    }
    evaluated: list[dict] = []
    for fold in splits["folds"]:
        evaluation = _rows_for(rows, fold["eval_origins"])
        visits = {r["target_visit_key"] for r in evaluation}
        train = _rows_for(rows, fold["train_origins"], visits)
        calibration = _rows_for(rows, fold["calibration_origins"], visits)
        if not train or not evaluation:
            continue
        y_train = np.array([r["y"] for r in train], dtype=float)
        y_cal = np.array([r["y"] for r in calibration], dtype=float)
        for name, fit in COMPARATORS.items():
            oof[name].extend(fit(train + calibration, np.concatenate([y_train, y_cal])).predict(evaluation).tolist())
        for name, fit in CANDIDATES.items():
            # identity: the estimator may use every allowed row; sigmoid: the map is fitted on the later,
            # reserved calibration origins and the estimator only on the earlier training origins
            whole = fit(train + calibration, np.concatenate([y_train, y_cal]))
            oof[f"{name}|identity"].extend(whole.predict(evaluation).tolist())
            model = fit(train, y_train)
            mapping = fit_sigmoid_calibration(model.predict(calibration), y_cal, protocol.logit_clip)
            oof[f"{name}|sigmoid"].extend(with_calibration(model, mapping).predict(evaluation).tolist())
        evaluated.extend(evaluation)
    y = np.array([r["y"] for r in evaluated], dtype=float)
    losses = {name: brier(np.array(values), y) for name, values in oof.items() if len(values) == len(y)}
    comparator = min(COMPARATORS, key=lambda name: (round(losses[name], 12), SIMPLICITY.index(name)))
    order = list(oof)
    candidate = min(
        (name for name in oof if "|" in name), key=lambda name: (round(losses[name], 12), order.index(name))
    )
    threshold = float(y.mean()) if len(y) else 0.5
    development = metric_block(evaluated, oof[candidate], oof[comparator], protocol, threshold)
    result = {
        "status": "EVALUATED",
        "splits": splits,
        "selected_comparator": comparator,
        "selected_candidate": candidate,
        "development_losses": {k: round6(v) for k, v in sorted(losses.items())},
        "development": development,
        "out_of_fold": evaluated,
        "oof_candidate": oof[candidate],
        "oof_baseline": oof[comparator],
    }
    final = fit_final(rows, splits, comparator, candidate, protocol)
    result.update(final)
    if splits["test_origins"]:
        test_rows = _rows_for(rows, splits["test_origins"])
        test_visits = {r["target_visit_key"] for r in test_rows}
        limit = local_midnight_utc(date.fromisoformat(splits["test_origins"][0]))
        before = [
            r
            for r in rows
            if r["origin_date"] < splits["test_origins"][0]
            and parse_utc(r["evidence_cutoff_utc"]) <= limit
            and r["target_visit_key"] not in test_visits
        ]
        test_models = fit_pair(before, comparator, candidate, protocol)
        result["test"] = metric_block(
            test_rows, test_models[1].predict(test_rows), test_models[0].predict(test_rows), protocol, threshold
        )
    return result


def fit_pair(rows: list[dict], comparator: str, candidate: str, protocol) -> tuple[Model, Model]:
    """Fit the selected comparator on all rows, and the candidate on the earlier 75 % of origins with its
    calibration map (if any) on the later 25 %."""
    y = np.array([r["y"] for r in rows], dtype=float)
    baseline = COMPARATORS[comparator](rows, y)
    name, calibration_kind = candidate.split("|")
    origins = sorted({r["origin_date"] for r in rows})
    if calibration_kind == "sigmoid" and len(origins) >= 4:
        cut = origins[-max(1, len(origins) // 4)]
        fit_rows = [r for r in rows if r["origin_date"] < cut]
        cal_rows = [r for r in rows if r["origin_date"] >= cut]
        model = CANDIDATES[name](fit_rows, np.array([r["y"] for r in fit_rows], dtype=float))
        mapping = fit_sigmoid_calibration(
            model.predict(cal_rows), np.array([r["y"] for r in cal_rows], dtype=float), protocol.logit_clip
        )
        model = with_calibration(model, mapping)
    else:
        model = CANDIDATES[name](rows, y)
    return baseline, model


def fit_final(rows: list[dict], splits: dict, comparator: str, candidate: str, protocol) -> dict:
    baseline, model = fit_pair(rows, comparator, candidate, protocol)
    return {"final_baseline": baseline, "final_candidate": model}
