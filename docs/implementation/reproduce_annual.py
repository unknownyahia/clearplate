"""Reproduce the annual count and score summary from raw rows (playbook Step 6), independently of the package.

    python3 docs/implementation/reproduce_annual.py WORKSPACE [--release ID] [--check RESULTS_JSON]

It uses only the standard library and none of ClearPlate's code. It finds the inspections capture behind the
workspace's current private release (``private/releases/<id>/manifest.json``, ``inputs[].raw_path``), checks its
SHA-256, and keeps the rows that the source rules of CONTRACTS section 5 accept: a facility ID and a record ID, a
civil date written as ``YYYY-MM-DD``, ``YYYY/MM/DD`` or ``YYYY/MM/DD 00:00:00+00``, and a score that is blank or a
decimal with at most two fraction digits in [0, 100]. ``TYPE`` ``1 - INSPECTION`` is a routine visit and
``2 - RE-INSPECTION`` a follow-up. For each year it prints the scored routine visits, distinct facilities, mean score,
median, share below 96 and scored follow-ups. With ``--check`` it compares those numbers with the ``latest`` rows of
an ``analysis`` results.json and exits 1 on any difference.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

DATES = (
    re.compile(r"(\d{4})-(\d{2})-(\d{2})"),
    re.compile(r"(\d{4})/(\d{2})/(\d{2})"),
    re.compile(r"(\d{4})/(\d{2})/(\d{2}) 00:00:00\+00"),
)
SCORE = re.compile(r"\d{1,3}(\.\d{1,2})?")
KINDS = {"1 - INSPECTION": "ROUTINE", "2 - RE-INSPECTION": "FOLLOW_UP"}


def civil_date(text: str) -> date | None:
    for form in DATES:
        match = form.fullmatch(text.strip())
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                return None
    return None


def raw_inspections(workspace: Path, release: str | None) -> Path:
    if release is None:
        release = json.loads((workspace / "private" / "current.json").read_text(encoding="utf-8"))["data_release_id"]
    manifest = json.loads((workspace / "private" / "releases" / release / "manifest.json").read_text(encoding="utf-8"))
    member = next(item for item in manifest["inputs"] if item["source"] == "inspections")
    path = workspace / member["raw_path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != member["payload_sha256"]:
        sys.exit(f"{path} does not match its SHA-256 in the release manifest")
    return path


def summary(path: Path) -> dict[int, dict]:
    years: dict[int, dict] = {}
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = [re.sub(r"[^a-z0-9]", "", name.lower()) for name in next(reader)]
        for values in reader:
            row = dict(zip(header, values, strict=True))
            facility, record, score_text = row["hsisid"].strip(), row["objectid"].strip(), row["score"].strip()
            day = civil_date(row["date"])
            if not facility or not record or day is None:
                continue
            if score_text and (not SCORE.fullmatch(score_text) or Decimal(score_text) > 100):
                continue  # quarantined: INVALID_SCORE
            kind = KINDS.get(row["type"].strip(), "OTHER")
            entry = years.setdefault(day.year, {"routine": [], "facilities": set(), "follow_ups": 0})
            if not score_text:
                continue  # an unscored visit: counted by the feed, not by the score summary
            if kind == "ROUTINE":
                entry["routine"].append(Decimal(score_text))
                entry["facilities"].add(facility)
            elif kind == "FOLLOW_UP":
                entry["follow_ups"] += 1
    out = {}
    for year, entry in sorted(years.items()):
        scores = entry["routine"]
        out[year] = {
            "routine_visits": len(scores),
            "facilities": len(entry["facilities"]),
            "mean_visit_weighted": float(sum(scores) / len(scores)) if scores else None,
            "q50": float(statistics.median(scores)) if scores else None,
            "share_below": sum(1 for s in scores if s < 96) / len(scores) if scores else None,
            "follow_up_visits": entry["follow_ups"],
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("workspace")
    parser.add_argument("--release")
    parser.add_argument("--check", help="an analysis results.json to compare with")
    args = parser.parse_args()
    years = summary(raw_inspections(Path(args.workspace), args.release))
    print("year  routine  facilities     mean  median  below96  follow-ups")
    for year, row in years.items():
        mean = "-" if row["mean_visit_weighted"] is None else f"{row['mean_visit_weighted']:.4f}"
        median = "-" if row["q50"] is None else f"{row['q50']:.1f}"
        below = "-" if row["share_below"] is None else f"{row['share_below'] * 100:.2f}%"
        print(
            f"{year}  {row['routine_visits']:7,}  {row['facilities']:10,}  {mean:>7}  {median:>6}  {below:>7}"
            f"  {row['follow_up_visits']:10,}"
        )
    if not args.check:
        return 0
    results = json.loads(Path(args.check).read_text(encoding="utf-8"))
    problems = []
    for row in results["annual"]:
        if row["population"] != "latest":
            continue
        mine = years.get(row["year"], {"routine_visits": 0, "facilities": 0, "follow_up_visits": 0})
        for key in ("routine_visits", "facilities", "follow_up_visits"):
            if row.get(key, 0) != mine.get(key, 0):
                problems.append(f"{row['year']} {key}: analysis {row.get(key)} raw {mine.get(key)}")
        for key in ("mean_visit_weighted", "q50", "share_below"):
            if row.get(key) is None and mine.get(key) is None:
                continue
            if row.get(key) is None or mine.get(key) is None or abs(row[key] - mine[key]) > 1e-9:
                problems.append(f"{row['year']} {key}: analysis {row.get(key)} raw {mine.get(key)}")
    for line in problems:
        print(f"MISMATCH {line}")
    checked = sum(1 for row in results["annual"] if row["population"] == "latest")
    print(f"checked {checked} years against {args.check}: {'OK' if not problems else f'{len(problems)} differences'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
