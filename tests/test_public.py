"""Public bundle, disclosure rules, publication, approvals and rollback (CONTRACTS sections 12-14)."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import DEMO, cli, kept_approvals, receipts
from wake_inspections.disclosure import changed_contributors, complement, consistent, delta_allowed, floor_status
from wake_inspections.public import Cell, inspection_monthly_cells, place_cells, violation_cells
from wake_inspections.util import connect


def public_rows(workspace: Path, view: str) -> list[dict]:
    pointer = json.loads((workspace / "public" / "current.json").read_text())
    folder = (workspace / "public" / pointer["manifest"]).parent
    with open(folder / "csv" / f"{view}.csv", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_demo_publishes_nine_monthly_rows_without_identifiers(demo_workspace: Path):
    rows = public_rows(demo_workspace, "inspection_monthly")
    assert len(rows) == 9
    statuses = {(r["slice_id"], r["metric_id"]): r["value_status"] for r in rows}
    assert statuses[("county.month.ALL", "mean_score")] == "partial"
    assert statuses[("county.month.FOLLOW_UP", "recorded_visits")] == "no_records"
    for path in (demo_workspace / "public").rglob("*"):
        if path.suffix in (".csv", ".json"):
            text = path.read_text(encoding="utf-8")
            assert "000001" not in text and "facility_id" not in text and "visit_key" not in text


def test_d1_d2_d4_rules():
    assert floor_status(0) == "no_records" and floor_status(9) == "suppressed" and floor_status(10) == "released"
    assert complement(30, {"A": 5, "B": 12, "C": 13}) == (
        "released",
        {"A": "suppressed", "B": "suppressed", "C": "released"},
    )
    assert complement(8, {"A": 5, "B": 3}) == ("suppressed", {"A": "suppressed", "B": "suppressed"})
    assert consistent([("x", "released"), ("x", "suppressed"), ("y", "released")]) == {
        "x": "suppressed",
        "y": "released",
    }


def test_d3_differencing():
    before, after = {str(i): 1 for i in range(10)}, {str(i): 1 for i in range(10)}
    after["3"] = 2
    assert changed_contributors(before, after) == 1
    assert not delta_allowed("research", 1) and delta_allowed("descriptive", 1) and delta_allowed("research", 0)


def test_monthly_cells_suppress_small_children_and_their_sibling():
    facts = [
        {
            "facility_id": f"f{i}",
            "date": "2024-03-04",
            "month": "2024-03",
            "year": "2024",
            "visit_type": "ROUTINE" if i < 12 else "FOLLOW_UP",
            "score": None,
            "scored": False,
        }
        for i in range(15)
    ]
    cells = inspection_monthly_cells(facts, set(), "r" * 32)
    status = {(c.slice_id, c.metric_id): c.status for c in cells}
    assert status[("county.month.ALL", "recorded_visits")] == "released"
    assert status[("county.month.FOLLOW_UP", "recorded_visits")] == "suppressed"
    assert status[("county.month.ROUTINE", "recorded_visits")] == "suppressed"  # D2: smallest released sibling
    assert status[("county.month.ALL", "mean_score")] == "no_records"


def test_suppressed_cells_blank_every_number():
    cell = Cell(
        view="v",
        metric_id="m",
        slice_id="s",
        period_start="2024-01-01",
        period_end="2024-01-31",
        data_release_id="r",
        value="5",
        numerator="1",
        denominator="2",
        status="suppressed",
    )
    row = cell.row()
    assert row["value_status"] == "suppressed" and row["value"] is None and row["numerator"] is None


def approval(
    path: Path,
    candidate: str,
    previous: str | None,
    kind: str = "human",
    channel: str = "public",
    rollback_target: str | None = None,
) -> Path:
    path.write_text(
        json.dumps(
            {
                "approval_id": f"appr-{candidate[:6]}",
                "approved_at_utc": "2024-02-20T09:00:00Z",
                "approver": "tester",
                "candidate_id": candidate,
                "channel": channel,
                "evidence": {},
                "expected_previous_id": previous,
                "kind": kind,
                "rollback_target": rollback_target,
                "schema_version": 1,
                "scope": ["descriptive"],
            }
        )
    )
    return path


@pytest.fixture
def replay_workspace(tmp_path: Path) -> tuple[Path, str]:
    """A replay run stages a candidate and never publishes."""
    workspace = tmp_path / "ws"
    result = cli(
        "run", "--profile", "replay", "--input-manifest", DEMO, "--workspace", workspace, clock="2024-02-10T00:00:00Z"
    )
    assert result.returncode == 0, result.stderr
    assert not (workspace / "public" / "current.json").exists()
    candidates = [p.name for p in (workspace / "private" / "candidates").iterdir() if p.is_dir()]
    assert len(candidates) == 1
    return workspace, candidates[0]


def test_publish_needs_a_matching_human_approval(replay_workspace, tmp_path):
    workspace, candidate = replay_workspace
    fixture_kind = approval(tmp_path / "a1.json", candidate, None, kind="fixture")
    assert (
        cli(
            "publish",
            "--candidate",
            candidate,
            "--approval",
            fixture_kind,
            "--workspace",
            workspace,
            clock="2024-02-11T00:00:00Z",
        ).returncode
        == 4
    )
    wrong = approval(tmp_path / "a2.json", "0" * 32, None)
    assert (
        cli(
            "publish",
            "--candidate",
            candidate,
            "--approval",
            wrong,
            "--workspace",
            workspace,
            clock="2024-02-11T00:00:00Z",
        ).returncode
        == 4
    )
    good = approval(tmp_path / "a3.json", candidate, None)
    result = cli(
        "publish", "--candidate", candidate, "--approval", good, "--workspace", workspace, clock="2024-02-11T00:00:00Z"
    )
    assert result.returncode == 0, result.stderr
    pointer = json.loads((workspace / "public" / "current.json").read_text())
    assert pointer["public_release_id"] == candidate
    status = json.loads((workspace / "public" / "status.json").read_text())
    assert status["last_good_public_release_id"] == candidate and status["last_attempt_status"] == "OK"
    ledger = (workspace / "private" / "ledger" / "public_exposure.csv").read_text()
    assert candidate in ledger
    assert cli("verify", "--release", candidate, "--channel", "public", "--workspace", workspace).returncode == 0
    assert receipts(workspace)[-1]["command"] == "verify"
    # every publish keeps the exact approval file it was given, refused ones included (full history)
    kept = {
        (folder / "approval.json").read_bytes()
        for folder in (workspace / "private" / "receipts").iterdir()
        if (folder / "approval.json").is_file()
    }
    assert kept == {Path(fixture_kind).read_bytes(), Path(wrong).read_bytes(), Path(good).read_bytes()}


def test_rollback_to_an_earlier_bundle(tmp_path):
    workspace = tmp_path / "ws"
    assert cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", workspace).returncode == 0
    first = json.loads((workspace / "public" / "current.json").read_text())["public_release_id"]
    facility_date = Path(__file__).resolve().parent / "fixtures" / "facility_date" / "input_manifest.json"
    if not facility_date.is_file():
        pytest.skip("facility_date fixture not copied into tests/fixtures")
    assert (
        cli("run", "--profile", "fixture", "--input-manifest", facility_date, "--workspace", workspace).returncode == 0
    )
    second = json.loads((workspace / "public" / "current.json").read_text())["public_release_id"]
    assert first != second
    ok = approval(tmp_path / "rb.json", first, second, rollback_target=first)
    result = cli(
        "rollback",
        "--channel",
        "public",
        "--release",
        first,
        "--approval",
        ok,
        "--workspace",
        workspace,
        clock="2024-03-01T00:00:00Z",
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((workspace / "public" / "current.json").read_text())["public_release_id"] == first
    assert kept_approvals(workspace, "rollback") == [Path(ok).read_bytes()]


def scored_fact(facility: str, year: str, score: str) -> dict:
    return {"facility_id": facility, "year": year, "scored": True, "score": Decimal(score)}


def test_places_are_pooled_year_by_year_and_d2_hides_a_neighbour():
    places = {f"RAL{i:03d}": "Raleigh" for i in range(12)} | {f"CAR{i:03d}": "Cary" for i in range(11)}
    places |= {f"TIN{i:03d}": "Tinytown" for i in range(12)}
    facts = [scored_fact(f"RAL{i:03d}", year, "95" if i % 2 else "98") for i in range(12) for year in ("2024", "2025")]
    facts += [scored_fact(f"CAR{i:03d}", year, "97") for i in range(11) for year in ("2024", "2025")]
    facts += [scored_fact(f"TIN{i:03d}", "2024", "99") for i in range(3)]  # 3 facilities in 2024: pooled
    facts += [scored_fact(f"TIN{i:03d}", "2025", "99") for i in range(12)]  # 12 in 2025: its own place
    cells = place_cells(facts, places, set(), "r1")
    status = {(c.period_start[:4], c.slice_id, c.metric_id): c.status for c in cells}
    assert status[("2024", "place.year.OTHER_PLACES", "scored_visits")] == "suppressed"
    assert status[("2024", "place.year.Cary", "scored_visits")] == "suppressed"  # D2: the smallest neighbour
    assert status[("2024", "place.year.Raleigh", "scored_visits")] == "released"
    assert ("2024", "place.year.Tinytown", "scored_visits") not in status
    assert status[("2025", "place.year.Tinytown", "scored_visits")] == "released"
    raleigh = {c.metric_id: c for c in cells if c.period_start == "2025-01-01" and c.slice_id == "place.year.Raleigh"}
    assert raleigh["share_below_96"].row()["value"] == "0.500000" and raleigh["facilities_inspected"].label == "Raleigh"
    for cell in cells:
        assert not any(name in json.dumps(cell.row()) for name in ("RAL0", "CAR0", "TIN0"))


def write_violations(folder: Path, rows: list[tuple], with_items: bool = True) -> None:
    (folder / "tables").mkdir(parents=True)
    con = connect()
    try:
        columns = "facility_id, violation_date, form_item, item_text, outcome_code, points"
        con.execute(
            f"CREATE TABLE v ({'facility_id VARCHAR, violation_date DATE, form_item INTEGER, item_text VARCHAR, '}"
            "outcome_code VARCHAR, points DECIMAL(6,2), code_status VARCHAR, severity VARCHAR, cdc_risk_factor VARCHAR)"
        )
        con.executemany(f"INSERT INTO v ({columns}, code_status) VALUES (?, ?, ?, ?, ?, ?, 'KNOWN')", rows)
        keep = "*" if with_items else "* EXCLUDE (form_item, item_text, outcome_code, points)"
        target = str(folder / "tables" / "fact_violation.parquet").replace("'", "''")
        con.execute(f"COPY (SELECT {keep} FROM v) TO '{target}' (FORMAT parquet)")
    finally:
        con.close()


def test_violation_items_follow_the_form_in_use(tmp_path: Path):
    """Item 28 was a good retail item on the 54-item form and a risk factor on the 56-item form from October 2021."""
    rows = [(f"f{i}", "2021-06-01", 28, "Pasteurized eggs used where required", "CDI", "0") for i in range(12)]
    rows += [
        (f"f{i}", "2021-11-01", 28, "Toxic substances properly identified stored & used", "R", "1.5") for i in range(12)
    ]
    write_violations(tmp_path, rows)
    facts = [{"facility_id": f"f{i}", "year": "2021", "scored": True} for i in range(12)]
    cells = violation_cells(tmp_path, facts, set(), "r1", {f"f{i}" for i in range(12)})
    items = {c.slice_id: c for c in cells if c.view == "violation_items_annual"}
    assert set(items) == {"item.year.form54.28", "item.year.form56.28"}
    assert items["item.year.form54.28"].label == "28 Pasteurized eggs used where required"
    assert items["item.year.form56.28"].label == "28 Toxic substances properly identified stored & used"
    county = {c.metric_id: c for c in cells if c.view == "violation_annual"}
    assert county["section_risk_factor"].value == "12" and county["section_good_retail"].value == "12"
    assert county["outcome_corrected"].value == "12" and county["zero_point_rows"].value == "12"
    assert county["violations_per_listed_visit"].value == "2.0000"
    unlisted = violation_cells(tmp_path, facts, set(), "r1", set())
    assert "violations_per_listed_visit" not in {c.metric_id for c in unlisted}  # no listed facility: no ratio
    assert county["section_unknown"].status == "no_records"
    assert all(c.status == "released" for c in items.values())


def test_a_release_without_form_items_gives_no_violation_cells(tmp_path: Path):
    write_violations(tmp_path, [("f1", "2024-01-02", None, None, None, None)], with_items=False)
    assert violation_cells(tmp_path, [], set(), "r1", set()) == []


def test_demo_bundle_records_the_catalog_and_lists_the_forms(demo_workspace: Path):
    pointer = json.loads((demo_workspace / "public" / "current.json").read_text())
    metrics = json.loads(((demo_workspace / "public" / pointer["manifest"]).parent / "metrics.json").read_text())
    assert metrics["catalog"]["inspection_monthly"] == "v1"
    # catalog v2 was approved on 22 December 2026 (docs/implementation/DISCLOSURE_REVIEW_V2.md)
    assert {metrics["catalog"][view] for view in ("place_annual", "violation_annual", "violation_items_annual")} == {
        "v2"
    }
    assert "still on the county's list" in metrics["definitions"]["violations_per_listed_visit"]
    assert metrics["data_class"] == "synthetic"
    assert metrics["forms"]["form56"]["risk_factor_items"] == [1, 29]
    for view in ("place_annual", "violation_annual", "violation_items_annual"):
        for row in public_rows(demo_workspace, view):
            assert "facility" not in row.get("slice_id", "")
