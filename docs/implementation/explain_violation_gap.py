"""Explain the difference between two violation extracts for one period, row content by row content.

    python3 docs/implementation/explain_violation_gap.py OLD.csv NEW.csv [--start 2024-01-01] [--end 2025-12-31]

Standard library only. ``OBJECTID`` is compared but never used to match rows, because the county renumbers it when the
layer is rebuilt. Rows are matched on every other field, with dates read as civil dates and runs of whitespace
collapsed. The script prints the rows in the period in each extract, the rows found in only one of them, how many of
the old-only rows belong to facilities that have no row at all in the new extract, and whether any old-only row
reappears in the new extract with another date.

On 22 December 2026 it explained the earlier prototype's 55,252 rows for 2024-2025 (the Hub extract, SHA-256 d9cba987…)
against the 54,062 rows of that day's layer capture: README, First live capture.
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys

csv.field_size_limit(2**31 - 1)


def rows(path: str):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = [name.strip().lower() for name in next(reader)]
        for values in reader:
            yield dict(zip(header, values, strict=True))


def day(text: str) -> str:
    return text.strip()[:10].replace("/", "-")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--start", default="2024-01-01")
    parser.add_argument("--end", default="2025-12-31")
    args = parser.parse_args()
    old_all, new_all = list(rows(args.old)), list(rows(args.new))
    names = sorted((set(old_all[0]) & set(new_all[0])) - {"objectid", "hsisid"}) if old_all and new_all else []
    fields = ["hsisid", *names]  # the facility first; OBJECTID never takes part
    when = fields.index("inspectdate")

    def content(row: dict) -> tuple:
        return tuple(day(row[n]) if n == "inspectdate" else " ".join(row[n].split()) for n in fields)

    def undated(key: tuple) -> tuple:
        return key[:when] + key[when + 1 :]

    in_period = lambda row: args.start <= day(row["inspectdate"]) <= args.end  # noqa: E731
    old, new = [r for r in old_all if in_period(r)], [r for r in new_all if in_period(r)]
    old_count = collections.Counter(content(r) for r in old)
    new_count = collections.Counter(content(r) for r in new)
    only_old, only_new = old_count - new_count, new_count - old_count
    print(f"rows {args.start} to {args.end}: old {len(old):,}, new {len(new):,}, difference {len(old) - len(new):,}")
    print(f"rows only in old: {sum(only_old.values()):,}; rows only in new: {sum(only_new.values()):,}")

    new_facilities = {" ".join(r["hsisid"].split()) for r in new_all}
    gone = collections.Counter()
    for key, count in only_old.items():
        if key[0] not in new_facilities:
            gone[key[0]] += count
    print(
        f"old-only rows of facilities with no row at all in new: {sum(gone.values()):,} rows, {len(gone):,} facilities"
    )

    new_undated = {undated(content(r)) for r in new_all}
    moved = sum(count for key, count in only_old.items() if undated(key) in new_undated)
    print(f"old-only rows that reappear in new with another date: {moved:,}")

    by_id = {r["objectid"]: r for r in new_all}
    shared = [r for r in old if r["objectid"] in by_id]
    renamed = sum(1 for r in shared if r["hsisid"].strip() != by_id[r["objectid"]]["hsisid"].strip())
    print(f"OBJECTIDs in both: {len(shared):,}; of those, naming another facility in new: {renamed:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
