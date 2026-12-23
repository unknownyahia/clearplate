"""Study protocols (TOML, CONTRACTS section 10) and the origin clock."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from ..errors import usage
from ..util import SAFE_NAME_RE, local_midnight_utc, sha256_bytes

FIELDS = {
    "protocol_id": str,
    "timezone": str,
    "origin_rule": str,
    "scoring_lead_minutes": int,
    "horizon_days": int,
    "grace_days": int,
    "threshold_below": (int, float),
    "material_gap_days": int,
    "returning_lookback_months": int,
    "routine_types": list,
    "covered_facility_types": list,
    "evidence_mode": str,
    "assumed_lag_days": int,
    "feature_spec": str,
    "label_version": str,
    "review_capacity_fraction": (int, float),
    "bootstrap_replicates": int,
    "bootstrap_seed": int,
    "logit_clip": (int, float),
}


@dataclass(frozen=True)
class Protocol:
    protocol_id: str
    timezone: str
    origin_rule: str
    scoring_lead_minutes: int
    horizon_days: int
    grace_days: int
    threshold_below: float
    material_gap_days: int
    returning_lookback_months: int
    routine_types: tuple[str, ...]
    covered_facility_types: tuple[str, ...]
    evidence_mode: str
    assumed_lag_days: int
    feature_spec: str
    label_version: str
    review_capacity_fraction: float
    bootstrap_replicates: int
    bootstrap_seed: int
    logit_clip: float
    sha256: str
    text: str

    def origin_utc(self, origin: date) -> datetime:
        return local_midnight_utc(origin)

    def scoring_window(self, origin: date) -> tuple[datetime, datetime]:
        """[origin_utc - 24 h, origin_utc - scoring_lead_minutes)."""
        start = self.origin_utc(origin)
        return start - timedelta(hours=24), start - timedelta(minutes=self.scoring_lead_minutes)

    def horizon(self, origin: date) -> tuple[date, date]:
        return origin, origin + timedelta(days=self.horizon_days - 1)

    def evidence_cutoff(self, origin: date) -> datetime:
        """Local midnight at the start of horizon_end + grace_days + 1 day, in UTC."""
        return local_midnight_utc(self.horizon(origin)[1] + timedelta(days=self.grace_days + 1))

    def lookback_start(self, origin: date) -> date:
        """The same day returning_lookback_months earlier (origins are first days of months)."""
        months = origin.year * 12 + origin.month - 1 - self.returning_lookback_months
        return date(months // 12, months % 12 + 1, origin.day)


def parse_protocol(raw: bytes, where: str = "protocol") -> Protocol:
    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise usage(f"{where} is not valid TOML: {exc}") from exc
    for name, kind in FIELDS.items():
        if name not in document:
            raise usage(f"{where} lacks {name}")
        if not isinstance(document[name], kind) or isinstance(document[name], bool):
            raise usage(f"{where}: {name} has the wrong type")
    if not SAFE_NAME_RE.fullmatch(document["protocol_id"]):
        raise usage(f"{where}: protocol_id must use letters, digits, '.', '_' or '-'")
    if document["timezone"] != "America/New_York":
        raise usage(f"{where}: timezone must be America/New_York")
    if document["origin_rule"] != "monthly_first":
        raise usage(f"{where}: origin_rule must be monthly_first")
    if document["evidence_mode"] not in ("observed_as_of", "event_order_only"):
        raise usage(f"{where}: evidence_mode must be observed_as_of or event_order_only")
    if document["horizon_days"] < 1 or document["grace_days"] < 0 or document["scoring_lead_minutes"] < 1:
        raise usage(f"{where}: horizon_days, grace_days and scoring_lead_minutes must be positive")
    values = {name: document[name] for name in FIELDS}
    values["threshold_below"] = float(values["threshold_below"])
    values["review_capacity_fraction"] = float(values["review_capacity_fraction"])
    values["logit_clip"] = float(values["logit_clip"])
    values["routine_types"] = tuple(values["routine_types"])
    values["covered_facility_types"] = tuple(values["covered_facility_types"])
    return Protocol(**values, sha256=sha256_bytes(raw), text=raw.decode("utf-8"))


def load_protocol(path: str | Path) -> Protocol:
    path = Path(path)
    if not path.is_file():
        raise usage(f"protocol file {path} does not exist")
    return parse_protocol(path.read_bytes(), str(path))


def parse_origin(protocol: Protocol, text: str) -> date:
    try:
        origin = date.fromisoformat(text)
    except ValueError as exc:
        raise usage(f"--origin must be a date (YYYY-MM-DD), not {text!r}") from exc
    if protocol.origin_rule == "monthly_first" and origin.day != 1:
        raise usage(f"origin {origin} is not the first day of a month (origin_rule monthly_first)")
    return origin
