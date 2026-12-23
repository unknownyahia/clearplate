"""Read the active public bundle for the dashboard. Reads public/ only; never touches private/."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

VIEWS = (
    "inspection_monthly",
    "score_distribution",
    "facility_type_annual",
    "source_reliability",
    "research_summary",
    "place_annual",
    "violation_annual",
    "violation_items_annual",
)
SHOWN = ("released", "partial")  # statuses whose value may be shown
BAND_ORDER = ["band_lt_80", "band_80_lt_90", "band_90_lt_93", "band_93_lt_96", "band_96_lt_98", "band_98_to_100"]
BAND_LABELS = {
    "band_lt_80": "<80",
    "band_80_lt_90": "80–<90",
    "band_90_lt_93": "90–<93",
    "band_93_lt_96": "93–<96",
    "band_96_lt_98": "96–<98",
    "band_98_to_100": "98–100",
}
STATUS_TEXT = {
    "released": "",
    "partial": "partial period",
    "suppressed": "suppressed (fewer than 10 facilities)",
    "no_records": "no records",
    "pending": "pending (outcomes not mature yet)",
    "unknown": "unknown",
}


class BundleError(Exception):
    """The dashboard cannot show a bundle; the message is shown to the reader as an explicit state."""


@dataclass
class Bundle:
    public_dir: Path
    pointer: dict
    manifest: dict
    status: dict | None
    filters: dict
    metrics: dict
    views: dict[str, list[dict]] = field(default_factory=dict)
    csv_bytes: dict[str, bytes] = field(default_factory=dict)

    @property
    def public_release_id(self) -> str:
        return self.pointer["public_release_id"]

    @property
    def data_release_id(self) -> str:
        return self.manifest["data_release_id"]

    def rows(self, view: str, **filters) -> list[dict]:
        return [row for row in self.views.get(view, []) if all(row.get(k) == v for k, v in filters.items())]

    def definition(self, metric_id: str) -> str:
        return self.metrics.get("definitions", {}).get(metric_id, metric_id)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_bundle(public_dir: str | Path) -> Bundle:
    """Resolve public/current.json, check the manifest and file digests, and read every view's CSV."""
    public_dir = Path(public_dir)
    pointer_path = public_dir / "current.json"
    if not pointer_path.is_file():
        raise BundleError("No public release has been published yet. The first approved bundle will appear here.")
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    manifest_path = (public_dir / pointer["manifest"]).resolve()
    if public_dir.resolve() not in manifest_path.parents or not manifest_path.is_file():
        raise BundleError("The public pointer names a bundle that is not available.")
    if _sha256(manifest_path) != pointer["manifest_sha256"]:
        raise BundleError("The public bundle's manifest does not match its pointer; nothing is shown.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    folder = manifest_path.parent
    for relative, digest in manifest["files"].items():
        path = folder / relative
        if not path.is_file() or _sha256(path) != digest:
            raise BundleError(f"The public bundle failed verification ({relative}); nothing is shown.")
    status_path = public_dir / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else None
    bundle = Bundle(
        public_dir=public_dir,
        pointer=pointer,
        manifest=manifest,
        status=status,
        filters=json.loads((folder / "filters.json").read_text(encoding="utf-8")),
        metrics=json.loads((folder / "metrics.json").read_text(encoding="utf-8")),
    )
    for view in VIEWS:
        path = folder / "csv" / f"{view}.csv"
        if path.is_file():
            data = path.read_bytes()
            bundle.csv_bytes[view] = data
            bundle.views[view] = list(csv.DictReader(data.decode("utf-8").splitlines()))
        else:
            bundle.views[view] = []
    return bundle


def number(text: str | None) -> float | None:
    return float(text) if text not in (None, "") else None


def monthly_series(bundle: Bundle, visit_type: str) -> list[dict]:
    """One row per month: recorded, scored and mean score, with each value's status."""
    by_month: dict[str, dict] = {}
    for row in bundle.rows("inspection_monthly", slice_id=f"county.month.{visit_type}"):
        entry = by_month.setdefault(row["period_start"][:7], {"month": row["period_start"][:7]})
        entry[row["metric_id"]] = number(row["value"])
        entry[f"{row['metric_id']}_status"] = row["value_status"]
    return [by_month[month] for month in sorted(by_month)]


def distribution(bundle: Bundle) -> list[dict]:
    out = []
    for row in bundle.rows("score_distribution"):
        if row["metric_id"] in BAND_LABELS:
            out.append(
                {
                    "year": row["period_start"][:4],
                    "band": BAND_LABELS[row["metric_id"]],
                    "band_order": BAND_ORDER.index(row["metric_id"]),
                    "scored_visits": number(row["value"]),
                    "status": row["value_status"],
                }
            )
    return sorted(out, key=lambda r: (r["year"], r["band_order"]))


def facility_types(bundle: Bundle) -> list[dict]:
    table: dict[tuple[str, str], dict] = {}
    for row in bundle.rows("facility_type_annual"):
        entry = table.setdefault(
            (row["period_start"][:4], row["facility_type"]),
            {"year": row["period_start"][:4], "facility_type": row["facility_type"]},
        )
        entry[row["metric_id"]] = number(row["value"])
        entry["status"] = row["value_status"]
    return [table[key] for key in sorted(table)]


def reliability(bundle: Bundle) -> list[dict]:
    table: dict[str, dict] = {}
    for row in bundle.rows("source_reliability"):
        source = row["slice_id"].split(".", 1)[1]
        table.setdefault(source, {"source": source})[row["metric_id"]] = row["value"]
    return [table[source] for source in sorted(table)]


def studies(bundle: Bundle) -> dict[str, dict]:
    """Per protocol: the 'all' summary and the per-origin cohort counts."""
    out: dict[str, dict] = {}
    for row in bundle.rows("research_summary"):
        protocol, scope = row["slice_id"][len("research.") :].rsplit(".", 1)
        study = out.setdefault(protocol, {"summary": {}, "origins": {}})
        cell = {
            "value": row["value"],
            "status": row["value_status"],
            "low": row["interval_low"],
            "high": row["interval_high"],
        }
        if scope == "all":
            study["summary"][row["metric_id"]] = cell
        else:
            study["origins"].setdefault(scope, {})[row["metric_id"]] = cell
    return out


def status_message(status: dict | None) -> tuple[str, str]:
    """(level, text) for the freshness banner: level is success, warning or error."""
    if not status:
        return "warning", "Freshness status is not available for this bundle."
    vintage = status["data_vintage_utc"][:10]
    if status["last_attempt_status"] == "FAILED":
        return "error", (
            f"The latest refresh failed at {status['last_attempt_at_utc']}. Showing the last good release "
            f"(data received {vintage})."
        )
    if status["last_attempt_status"] == "STALE" or status["warning"] == "SOURCE_STALE":
        return "warning", f"Data may be stale: the newest source capture was received {vintage}."
    if status["warning"] == "STRUCTURAL_ONLY_INPUT":
        return "warning", (
            f"Data received {vintage}. Some sources could not be count-checked against the feed "
            "(structural checks only)."
        )
    return (
        "success",
        f"Data received {vintage}; last checked {status['last_attempt_at_utc'][:16].replace('T', ' ')} UTC.",
    )


# ----------------------------------------------------------------------------- page helpers


def catalog(bundle: Bundle, view: str) -> str:
    """v1 or v2; v2-proposed in a bundle built before the v2 review; absent before catalogs were recorded."""
    return bundle.metrics.get("catalog", {}).get(view, "v1" if view in VIEWS[:5] else "absent")


def data_class(bundle: Bundle) -> str | None:
    return bundle.metrics.get("data_class")


def label(bundle: Bundle, view: str, slice_id: str) -> str:
    return bundle.filters.get(view, {}).get("slices", {}).get(slice_id, slice_id)


def years_table(bundle: Bundle) -> list[dict]:
    """Per year: scored visits, share below 96 (from the bands at or above 96), mean score (from monthly sums)."""
    bands: dict[str, dict] = {}
    for row in bundle.rows("score_distribution"):
        bands.setdefault(row["period_start"][:4], {})[row["metric_id"]] = row
    sums: dict[str, list[float]] = {}
    for row in bundle.rows("inspection_monthly", slice_id="county.month.ALL", metric_id="mean_score"):
        if row["value_status"] in SHOWN and row["numerator"] and row["denominator"]:
            total = sums.setdefault(row["period_start"][:4], [0.0, 0.0])
            total[0] += float(row["numerator"])
            total[1] += float(row["denominator"])
    out = []
    for year in sorted(bands):
        cells = bands[year]
        scored, high, top = cells.get("scored_visits"), cells.get("band_96_lt_98"), cells.get("band_98_to_100")
        share = None
        if all(c is not None and c["value_status"] in SHOWN for c in (scored, high, top)) and number(scored["value"]):
            share = 1 - (number(high["value"]) + number(top["value"])) / number(scored["value"])
        mean = sums[year][0] / sums[year][1] if year in sums and sums[year][1] else None
        partial = any(c["value_status"] == "partial" for c in cells.values())
        out.append(
            {
                "year": year,
                "scored": number(scored["value"]) if scored else None,
                "share_below_96": share,
                "mean": mean,
                "partial": partial,
            }
        )
    return out


def latest_complete_month(bundle: Bundle) -> dict | None:
    months = [m for m in monthly_series(bundle, "ALL") if m.get("recorded_visits_status") == "released"]
    return months[-1] if months else None


def same_month_last_year(bundle: Bundle, month: str) -> dict | None:
    target = f"{int(month[:4]) - 1}{month[4:]}"
    return next((m for m in monthly_series(bundle, "ALL") if m["month"] == target), None)


def source_rows(bundle: Bundle) -> dict[str, dict]:
    return {row["source"]: row for row in reliability(bundle)}


def complete_years(rows: list[dict]) -> list[str]:
    return [row["year"] for row in rows if not row["partial"]]


def place_table(bundle: Bundle, year: str) -> list[dict]:
    table: dict[str, dict] = {}
    for row in bundle.rows("place_annual"):
        if row["period_start"][:4] != year:
            continue
        entry = table.setdefault(
            row["slice_id"], {"slice_id": row["slice_id"], "place": label(bundle, "place_annual", row["slice_id"])}
        )
        entry[row["metric_id"]] = number(row["value"])
        entry["status"] = row["value_status"]
    return sorted(table.values(), key=lambda e: (-(e.get("scored_visits") or 0), e["place"]))


def place_years(bundle: Bundle) -> list[str]:
    return sorted({row["period_start"][:4] for row in bundle.rows("place_annual")})


def violation_year(bundle: Bundle, year: str) -> dict[str, dict]:
    return {
        row["metric_id"]: {
            "value": number(row["value"]),
            "status": row["value_status"],
            "numerator": number(row["numerator"]),
            "denominator": number(row["denominator"]),
        }
        for row in bundle.rows("violation_annual")
        if row["period_start"][:4] == year
    }


def violation_years(bundle: Bundle) -> list[dict]:
    out: dict[str, dict] = {}
    for row in bundle.rows("violation_annual"):
        entry = out.setdefault(row["period_start"][:4], {"year": row["period_start"][:4], "partial": False})
        entry[row["metric_id"]] = number(row["value"])
        entry["partial"] = entry["partial"] or row["value_status"] == "partial"
    return [out[year] for year in sorted(out)]


def forms(bundle: Bundle) -> dict[str, dict]:
    """The state inspection forms that item numbers refer to (metrics.json); empty for older bundles."""
    return bundle.metrics.get("forms") or {}


def item_section(bundle: Bundle, form: str | None, item: int | None) -> str | None:
    spec = forms(bundle).get(form or "")
    if not spec or item is None:
        return None
    for section in ("risk_factor", "good_retail"):
        low, high = spec[f"{section}_items"]
        if low <= item <= high:
            return section
    return None


def violation_items(bundle: Bundle, year: str) -> list[dict]:
    """Form items cited in one year. Slices are item.year.<form>.<number>: numbers only compare within one form."""
    items = []
    for row in bundle.rows("violation_items_annual"):
        if row["period_start"][:4] != year:
            continue
        parts = row["slice_id"].split(".")
        form = parts[2] if len(parts) == 4 else None
        item = int(parts[-1]) if parts[-1].isascii() and parts[-1].isdigit() else None
        description = label(bundle, "violation_items_annual", row["slice_id"]).partition(" ")[2]
        items.append(
            {
                "form": form,
                "item": item,
                "section": item_section(bundle, form, item),
                "added": item is not None and item in (forms(bundle).get(form or "", {}).get("added_items") or []),
                "description": description.replace("; ", ", ").replace(";", ","),
                "rows": number(row["value"]),
                "status": row["value_status"],
            }
        )
    return sorted(
        items, key=lambda i: (-(i["rows"] or 0) if i["status"] in SHOWN else 1, i["form"] or "", i["item"] or 0)
    )


def disclosure_counts(bundle: Bundle) -> dict[str, int]:
    counts: dict[str, int] = {}
    for rows in bundle.views.values():
        for row in rows:
            counts[row["value_status"]] = counts.get(row["value_status"], 0) + 1
    return counts
