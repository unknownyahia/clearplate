"""A synthetic multi-year development fixture for the research lane (no real facility data).

    python -m wake_inspections.synthetic OUT_DIR [--facilities 160] [--seed 7]

It writes inspections.csv, violations.csv, inventory.csv and input_manifest.json in the live feed's
column layout. Each facility has a persistent quality level, so prior scores carry signal and the
candidate model has something to learn. Data class is ``synthetic``, so the fixture profile accepts it.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import uuid
from datetime import date, timedelta
from pathlib import Path

from .util import sha256_bytes

TYPES = [
    ("Restaurant", 0.62),
    ("Food Stand", 0.14),
    ("Mobile Food Units", 0.07),
    ("Meat Market", 0.05),
    ("Institutional Food Service", 0.05),
    ("Limited Food Service", 0.04),
    ("Private School Lunchrooms", 0.03),
]
CODES = ["2-301.14", "3-501.16", "4-601.11", "6-501.12", "3-302.11", "5-205.11", "4-302.14", "7-201.11"]


def _csv(header: list[str], rows: list[list], bom: bool = False) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    data = buffer.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + data) if bom else data


def _stamp(day: date) -> str:
    return day.strftime("%Y/%m/%d 00:00:00+00")


def make_development_fixture(
    target: Path,
    facilities: int = 160,
    seed: int = 7,
    start: date = date(2018, 1, 1),
    end: date = date(2024, 12, 31),
    received: str = "2025-01-15T12:00:00Z",
) -> Path:
    rng = random.Random(seed)
    target.mkdir(parents=True, exist_ok=True)
    inspections, violations, inventory = [], [], []
    names = [name for name, _ in TYPES]
    weights = [weight for _, weight in TYPES]
    oid = vid = 0
    for index in range(facilities):
        facility = f"0409201{index:04d}"
        quality = rng.gauss(96.2, 1.9)
        drift = rng.gauss(0.0, 0.25)
        inventory.append(
            [
                index + 1,
                facility,
                f"Synthetic facility {index + 1}",
                "Raleigh",
                f"276{rng.randint(0, 99):02d}",
                rng.choices(names, weights)[0],
            ]
        )
        day = start + timedelta(days=rng.randint(0, 180))
        while day <= end:
            years = (day - start).days / 365.25
            score = max(78.0, min(100.0, quality + drift * years + rng.gauss(0, 1.4)))
            score = round(score * 2) / 2
            oid += 1
            blank = rng.random() < 0.03
            inspections.append(
                [
                    oid,
                    facility,
                    "" if blank else f"{score:g}",
                    _stamp(day),
                    "Routine visit",
                    "1 - INSPECTION",
                    "Synthetic Inspector",
                    "Not Provided",
                ]
            )
            for _ in range(max(0, int(rng.gauss((100 - score) / 1.5, 1.0)))):
                vid += 1
                violations.append(
                    [
                        vid,
                        facility,
                        _stamp(day),
                        rng.choice(["Supervision", "Food", "Equipment"]),
                        "",
                        "",
                        rng.choice(CODES),
                        rng.choice(["Priority", "Core", "Priority Foundation"]),
                        "Synthetic",
                        "Synthetic Inspector",
                        "Synthetic note",
                        "0.5",
                        "OUT",
                        "OUT",
                        rng.choice(["Improper holding", "Poor hygiene", ""]),
                        "",
                        "Not Provided",
                    ]
                )
            if score < 92 and rng.random() < 0.6:
                oid += 1
                follow = day + timedelta(days=rng.randint(7, 20))
                if follow <= end:
                    inspections.append(
                        [
                            oid,
                            facility,
                            "",
                            _stamp(follow),
                            "Follow-up",
                            "2 - RE-INSPECTION",
                            "Synthetic Inspector",
                            "Not Provided",
                        ]
                    )
            day += timedelta(days=rng.randint(140, 230))
    payloads = {
        "inspections": _csv(
            ["OBJECTID", "HSISID", "SCORE", "DATE_", "DESCRIPTION", "TYPE", "INSPECTOR", "PERMITID"],
            inspections,
            bom=True,
        ),
        "violations": _csv(
            [
                "OBJECTID",
                "HSISID",
                "INSPECTDATE",
                "CATEGORY",
                "STATECODE",
                "QUESTIONNO",
                "VIOLATIONCODE",
                "SEVERITY",
                "SHORTDESC",
                "INSPECTEDBY",
                "COMMENTS",
                "POINTVALUE",
                "OBSERVATIONTYPE",
                "VIOLATIONTYPE",
                "CDCRISKFACTOR",
                "CDCDATAITEM",
                "PERMITID",
            ],
            violations,
            bom=True,
        ),
        "inventory": _csv(["OBJECTID", "HSISID", "NAME", "CITY", "POSTALCODE", "FACILITYTYPE"], inventory, bom=True),
    }
    counts = {"inspections": len(inspections), "violations": len(violations), "inventory": len(inventory)}
    members = []
    for number, (source, payload) in enumerate(payloads.items(), 1):
        (target / f"{source}.csv").write_bytes(payload)
        members.append(
            {
                "bytes": len(payload),
                "corroboration": {
                    "count_after": counts[source],
                    "count_before": counts[source],
                    "method": "declared_count",
                },
                "file": f"{source}.csv",
                "payload_sha256": sha256_bytes(payload),
                "received_at_utc": received,
                "snapshot_id": str(uuid.UUID(int=(seed << 64) + number)),
                "source": source,
            }
        )
    manifest = {
        "data_class": "synthetic",
        "key_modes": {"inspections": "object_id", "inventory": "facility_id", "violations": "object_id"},
        "policy_versions": {
            "contract": "sources-1",
            "history": "history-1",
            "quality": "quality-1",
            "transform": "transform-1",
        },
        "schema_version": 2,
        "snapshot_sets": [{"members": members, "pull_id": f"synthetic-dev-{seed}"}],
    }
    path = target / "input_manifest.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write the synthetic research development fixture.")
    parser.add_argument("target")
    parser.add_argument("--facilities", type=int, default=160)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    path = make_development_fixture(Path(args.target), args.facilities, args.seed)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
