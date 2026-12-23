"""Comparators and candidates (SYSTEM_DESIGN section 9), written in NumPy so fitted models are plain JSON.

- prevalence: the training rate.
- last_score / trailing_mean: single-feature logistic mappings with a prevalence fallback.
- logistic: L2-regularized logistic regression with mean imputation, missing indicators and scaling.
- tree: a shallow regression tree on the outcome (squared-error, i.e. Brier) with median imputation.
Each model can carry a sigmoid calibration map fitted on later, disjoint development rows.
"""

from __future__ import annotations

import math
from functools import partial

import numpy as np

from ..util import canonical, sha256_bytes

BASE_FEATURES = [
    "last_routine_score",
    "days_since_routine",
    "mean_score_365d",
    "min_score_365d",
    "sd_score_365d",
    "scored_routine_365d",
    "routine_visits_365d",
    "followup_visits_365d",
    "score_trend",
    "available_history_days",
]
CALENDAR = ["origin_month_sin", "origin_month_cos"]
# Model inputs are capped at the 24-month lookback, so the history depth of later origins never
# extrapolates beyond what earlier training origins could see. Stored features keep their raw values.
CAPS = {"available_history_days": 730.0, "days_since_routine": 730.0}
EPS = 1e-6


def _clip(p, clip: float = EPS):
    return np.clip(np.asarray(p, dtype=float), clip, 1 - clip)


def logit(p, clip: float = EPS):
    p = _clip(p, clip)
    return np.log(p / (1 - p))


def sigmoid(z):
    z = np.asarray(z, dtype=float)
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def raw_matrix(rows: list[dict], features: list[str]) -> np.ndarray:
    """Feature values as floats with NaN for missing; calendar features derived from origin_month."""
    out = np.full((len(rows), len(features)), np.nan)
    for i, row in enumerate(rows):
        for j, name in enumerate(features):
            if name == "origin_month_sin":
                value = math.sin(2 * math.pi * (row["origin_month"] - 1) / 12)
            elif name == "origin_month_cos":
                value = math.cos(2 * math.pi * (row["origin_month"] - 1) / 12)
            else:
                value = row.get(name)
            if value is not None:
                out[i, j] = min(float(value), CAPS[name]) if name in CAPS else float(value)
    return out


def fit_logistic(x: np.ndarray, y: np.ndarray, c: float = 1.0, iterations: int = 50) -> tuple[np.ndarray, float]:
    """Newton-Raphson for L2-penalized logistic regression (penalty 1/(2C) on weights, not on the intercept)."""
    n, k = x.shape
    design = np.hstack([np.ones((n, 1)), x])
    beta = np.zeros(k + 1)
    prevalence = min(max(y.mean(), EPS), 1 - EPS) if n else 0.5
    beta[0] = math.log(prevalence / (1 - prevalence))
    penalty = np.full(k + 1, 1.0 / c)
    penalty[0] = 0.0
    for _ in range(iterations):
        p = sigmoid(design @ beta)
        gradient = design.T @ (p - y) + penalty * beta
        weights = p * (1 - p)
        hessian = (design * weights[:, None]).T @ design + np.diag(penalty) + 1e-9 * np.eye(k + 1)
        step = np.linalg.solve(hessian, gradient)
        beta -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return beta[1:], float(beta[0])


class Model:
    """A fitted model as a JSON-ready dictionary plus a predict method."""

    def __init__(self, spec: dict) -> None:
        self.spec = spec

    @property
    def version(self) -> str:
        return f"{self.spec['kind']}-{sha256_bytes(canonical(self.spec))[:12]}"

    @property
    def artifact_sha256(self) -> str:
        return sha256_bytes(canonical(self.spec))

    def predict(self, rows: list[dict]) -> np.ndarray:
        kind = self.spec["kind"]
        if not rows:
            return np.zeros(0)
        if kind == "prevalence":
            p = np.full(len(rows), self.spec["prevalence"])
        elif kind == "single_feature_logistic":
            x = raw_matrix(rows, [self.spec["feature"]])[:, 0]
            p = np.where(
                np.isnan(x),
                self.spec["fallback"],
                sigmoid(self.spec["intercept"] + self.spec["coef"] * np.nan_to_num(x)),
            )
        elif kind == "logistic":
            x = self._prepared(rows)
            p = sigmoid(self.spec["intercept"] + x @ np.asarray(self.spec["coef"]))
        elif kind == "tree":
            x = self._prepared(rows)
            p = np.array([self._leaf(self.spec["tree"], row) for row in x])
        else:
            raise ValueError(f"unknown model kind {kind}")
        calibration = self.spec.get("calibration")
        if calibration:
            p = sigmoid(calibration["a"] * logit(p) + calibration["b"])
        return np.clip(p, 0.0, 1.0)

    def _prepared(self, rows: list[dict]) -> np.ndarray:
        raw = raw_matrix(rows, self.spec["features"])
        fill = np.asarray(self.spec["impute"])
        missing = np.isnan(raw)
        filled = np.where(missing, fill, raw)
        parts = [filled]
        if self.spec.get("indicators"):
            parts.append(missing[:, self.spec["indicators"]].astype(float))
        x = np.hstack(parts)
        if self.spec.get("scale"):
            x = (x - np.asarray(self.spec["scale"]["mean"])) / np.asarray(self.spec["scale"]["sd"])
        return x

    @staticmethod
    def _leaf(node: dict, row: np.ndarray) -> float:
        while "value" not in node:
            node = node["left"] if row[node["feature"]] <= node["threshold"] else node["right"]
        return node["value"]


def _prepare_training(rows: list[dict], features: list[str], strategy: str, scale: bool):
    raw = raw_matrix(rows, features)
    missing = np.isnan(raw)
    reducer = np.nanmedian if strategy == "median" else np.nanmean
    # A column with no observed value is filled with 0 (and gets no indicator); reducing only the columns
    # that have data avoids numpy's all-NaN warnings.
    fill = np.zeros(raw.shape[1])
    observed = ~np.all(missing, axis=0)
    if observed.any():
        fill[observed] = reducer(raw[:, observed], axis=0)
    indicators = [j for j in range(len(features)) if missing[:, j].any() and not missing[:, j].all()]
    x = np.hstack([np.where(missing, fill, raw), missing[:, indicators].astype(float)])
    spec_scale = None
    if scale:
        mean, sd = x.mean(axis=0), x.std(axis=0)
        sd = np.where(sd < 1e-12, 1.0, sd)
        x = (x - mean) / sd
        spec_scale = {"mean": mean.tolist(), "sd": sd.tolist()}
    return x, fill.tolist(), indicators, spec_scale


def fit_prevalence(y: np.ndarray) -> Model:
    return Model({"kind": "prevalence", "prevalence": float(y.mean()) if len(y) else 0.5})


def fit_single(rows: list[dict], y: np.ndarray, feature: str) -> Model:
    prevalence = float(y.mean()) if len(y) else 0.5
    x = raw_matrix(rows, [feature])[:, 0]
    known = ~np.isnan(x)
    if known.sum() < 2 or len(set(y[known].tolist())) < 2:
        return Model(
            {
                "kind": "single_feature_logistic",
                "feature": feature,
                "coef": 0.0,
                "intercept": float(logit([prevalence])[0]),
                "fallback": prevalence,
            }
        )
    coef, intercept = fit_logistic(x[known][:, None], y[known], c=1e6)
    return Model(
        {
            "kind": "single_feature_logistic",
            "feature": feature,
            "coef": float(coef[0]),
            "intercept": intercept,
            "fallback": prevalence,
        }
    )


def fit_logistic_model(rows: list[dict], y: np.ndarray, c: float) -> Model:
    features = BASE_FEATURES + CALENDAR
    x, fill, indicators, scale = _prepare_training(rows, features, "mean", scale=True)
    coef, intercept = fit_logistic(x, y, c=c)
    return Model(
        {
            "kind": "logistic",
            "features": features,
            "impute": fill,
            "indicators": indicators,
            "scale": scale,
            "coef": coef.tolist(),
            "intercept": intercept,
            "params": {"C": c},
        }
    )


def _grow(x: np.ndarray, y: np.ndarray, depth: int, min_leaf: int) -> dict:
    value = float(y.mean())
    if depth == 0 or len(y) < 2 * min_leaf or np.all(y == y[0]):
        return {"value": value}
    best = None
    total_sum, n = y.sum(), len(y)
    for j in range(x.shape[1]):
        order = np.argsort(x[:, j], kind="mergesort")
        xs, ys = x[order, j], y[order]
        left_sum = np.cumsum(ys)[:-1]
        left_n = np.arange(1, n)
        valid = (left_n >= min_leaf) & (n - left_n >= min_leaf) & (xs[:-1] < xs[1:])
        if not valid.any():
            continue
        right_sum = total_sum - left_sum
        gain = left_sum**2 / left_n + right_sum**2 / (n - left_n)
        gain = np.where(valid, gain, -np.inf)
        i = int(np.argmax(gain))
        if best is None or gain[i] > best[0] + 1e-12:
            best = (gain[i], j, float((xs[i] + xs[i + 1]) / 2))
    if best is None:
        return {"value": value}
    _, feature, threshold = best
    mask = x[:, feature] <= threshold
    return {
        "feature": int(feature),
        "threshold": threshold,
        "left": _grow(x[mask], y[mask], depth - 1, min_leaf),
        "right": _grow(x[~mask], y[~mask], depth - 1, min_leaf),
    }


def fit_tree_model(rows: list[dict], y: np.ndarray, depth: int, min_leaf: int) -> Model:
    features = BASE_FEATURES + CALENDAR
    x, fill, indicators, _ = _prepare_training(rows, features, "median", scale=False)
    tree = _grow(x, y.astype(float), depth, min_leaf)
    return Model(
        {
            "kind": "tree",
            "features": features,
            "impute": fill,
            "indicators": indicators,
            "scale": None,
            "tree": tree,
            "params": {"depth": depth, "min_leaf": min_leaf},
        }
    )


def fit_sigmoid_calibration(p: np.ndarray, y: np.ndarray, clip: float) -> dict | None:
    """Platt scaling on logit(p); None when the calibration rows cannot identify it."""
    if len(y) < 10 or len(set(y.tolist())) < 2:
        return None
    coef, intercept = fit_logistic(logit(p, clip)[:, None], y, c=1e6)
    return {"a": float(coef[0]), "b": intercept}


def with_calibration(model: Model, calibration: dict | None) -> Model:
    return Model({**model.spec, "calibration": calibration})


COMPARATORS = {
    "prevalence": lambda rows, y: fit_prevalence(y),
    "last_score": lambda rows, y: fit_single(rows, y, "last_routine_score"),
    "trailing_mean": lambda rows, y: fit_single(rows, y, "mean_score_365d"),
}
CANDIDATES = {
    **{f"logistic_C{c:g}": partial(fit_logistic_model, c=c) for c in (0.1, 1.0, 10.0)},
    **{f"tree_d{d}_leaf{m}": partial(fit_tree_model, depth=d, min_leaf=m) for d in (2, 4) for m in (50, 100)},
}
