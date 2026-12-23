"""Compute the --compare golden groups with the package's own functions.

    python -m wake_inspections.golden EXPORT_DIR OUTPUT.json

EXPORT_DIR is a folder written by ``docs/implementation/check_examples.py --export``. The output is
the JSON object that ``check_examples.py --compare`` reads: point_in_time, labels, evaluation and
disclosure, each computed from the exported research/ and disclosure/ files.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

from .catalog import DDL
from .disclosure import FLOOR, complement, delta_allowed
from .research.data import as_of_versions, pinned_position
from .research.evaluation import compare_group
from .research.labels import adjudicate, material_gap
from .util import connect, local_midnight_utc, parse_utc, utc_text


def point_in_time(case: dict) -> dict:
    con = connect()
    try:
        for statement in DDL:
            con.execute(statement)
        for release in case["releases"]:
            con.execute(
                "INSERT INTO control.release (data_release_id, history_position_max, ready_at_utc) "
                "VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
                [release["data_release_id"], release["history_position_max"], release["ready_at_utc"]],
            )
        for v in case["versions"]:
            con.execute(
                "INSERT INTO silver.visit_version (visit_key, version_seq, history_position, state, facility_id, "
                "event_date, visit_type, score, score_status) VALUES (?, ?, ?, ?, ?, CAST(? AS DATE), ?, "
                "CAST(? AS DECIMAL(5,2)), ?)",
                [
                    v["visit_key"],
                    v["version_seq"],
                    v["history_position"],
                    v["state"],
                    v["facility_id"],
                    v["event_date"],
                    v["visit_type"],
                    None if v["score"] is None else str(v["score"]),
                    v["score_status"],
                ],
            )
        result = {}
        for origin in case["origins"]:
            _, position = pinned_position(con, origin["scoring_started_at_utc"])
            rows = as_of_versions(con, date.fromisoformat(origin["origin_date"]), position)
            result[origin["origin_date"]] = {
                r["visit_key"]: float(r["score"]) for r in rows if r["state"] == "PRESENT" and r["score"] is not None
            }
        return result
    finally:
        con.close()


def labels(document: dict) -> dict:
    protocol = document["protocol"]
    origin = date.fromisoformat(document["origin_date"])
    horizon_start = origin
    horizon_end = origin + timedelta(days=protocol["horizon_days"] - 1)
    cutoff = local_midnight_utc(horizon_end + timedelta(days=protocol["grace_days"] + 1))
    origin_utc = parse_utc(document["origin_utc"])
    outcomes = {}
    for name, case in document["cases"].items():
        versions: dict[str, list[dict]] = {}
        for version in case["versions"]:
            versions.setdefault(version["visit_key"], []).append(version)
        gap = material_gap(case["captures_utc"], origin_utc, cutoff, protocol["material_gap_days"])
        outcome = adjudicate(
            case["facility_id"],
            versions,
            case["evidence"],
            horizon_start=horizon_start,
            horizon_end=horizon_end,
            cutoff=cutoff,
            coverage_gap=gap,
            routine_types=protocol["routine_types"],
            threshold_below=protocol["threshold_below"],
        )
        outcomes[name] = {
            "status": outcome["status"],
            "label": outcome["label"],
            "target_visit_key": outcome["target_visit_key"],
        }
    return {
        "horizon_start": horizon_start.isoformat(),
        "horizon_end": horizon_end.isoformat(),
        "evidence_cutoff_utc": utc_text(cutoff),
        "outcomes": outcomes,
    }


def disclosure(document: dict) -> dict:
    floor = document.get("facility_floor", FLOOR)
    result = {}
    for name, case in document["deltas"].items():
        changed = 1 if case["initial_contribution"] != case["new_contribution"] else 0
        result[name] = {
            "before_distinct_facilities": case["facility_count"],
            "after_distinct_facilities": case["facility_count"],
            "changed_contributors": changed,
            "release_delta_allowed": delta_allowed(case["cell_kind"], changed, floor),
        }
    for name, hierarchy in document["hierarchies"].items():
        total, children = complement(hierarchy["total_facilities"], hierarchy["children"], floor)
        result[name] = {"total": total, "children": children}
    return result


def compute(export: Path) -> dict:
    research = export / "research"
    pit = json.loads((research / "point_in_time_case.json").read_text(encoding="utf-8"))
    label_doc = json.loads((research / "label_cases.json").read_text(encoding="utf-8"))
    evaluation_doc = json.loads((research / "evaluation_cases.json").read_text(encoding="utf-8"))
    disclosure_doc = json.loads((export / "disclosure" / "disclosure_cases.json").read_text(encoding="utf-8"))
    return {
        "point_in_time": point_in_time(pit),
        "labels": labels(label_doc),
        "evaluation": {name: compare_group(rows) for name, rows in evaluation_doc["cases"].items()},
        "disclosure": disclosure(disclosure_doc),
    }


def main(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 2:
        raise SystemExit("usage: python -m wake_inspections.golden EXPORT_DIR OUTPUT.json")
    result = compute(Path(args[0]))
    Path(args[1]).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args[1]}")


if __name__ == "__main__":
    main()
