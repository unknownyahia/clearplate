"""Step 6 historical analysis: outputs, raw-row reproduction, statistics and protocol checks (CONTRACTS section 18)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from conftest import ROOT, cli
from wake_inspections.analysis import demean, load_analysis_protocol, ols_clustered
from wake_inspections.errors import CommandError
from wake_inspections.synthetic import make_development_fixture

REPRODUCE = ROOT / "docs" / "implementation" / "reproduce_annual.py"
PROTOCOL = """protocol_id = "historical-test"
status = "exploratory"
first_year = 2018
last_year = 2024
panel_start = 2018
panel_end = 2024
threshold_below = 96
low_threshold = 90
quantiles = [0.10, 0.25, 0.50, 0.75, 0.90]
routine_types = ["ROUTINE"]
follow_up_types = ["FOLLOW_UP"]
follow_up_window_days = 60
form_switch = "2021-10-01"
small_group_facilities = 10
bootstrap_replicates = 200
bootstrap_seed = 7
reference_exports = ""
"""


@pytest.fixture(scope="module")
def synthetic_workspace(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("analysis")
    data = make_development_fixture(root / "data", facilities=50, seed=5, start=date(2018, 1, 1))
    workspace = root / "ws"
    assert cli("run", "--profile", "fixture", "--input-manifest", data, "--workspace", workspace).returncode == 0
    return workspace


def test_analysis_writes_its_outputs_and_matches_raw_rows(synthetic_workspace: Path, tmp_path: Path):
    protocol = tmp_path / "historical-test.toml"
    protocol.write_text(PROTOCOL)
    first = cli("analysis", "--protocol", protocol, "--workspace", synthetic_workspace)
    assert first.returncode == 0, first.stderr
    folder = next((synthetic_workspace / "private" / "analysis" / "historical-test").iterdir())
    results = json.loads((folder / "results.json").read_text())
    latest = [row for row in results["annual"] if row["population"] == "latest"]
    assert [row["year"] for row in latest] == list(range(2018, 2025))
    assert 0 < results["populations"]["stable_panel"] <= results["populations"]["latest"]
    for model in ("unadjusted", "adjusted", "within_facility"):
        block = results["trend"][model]
        assert np.isfinite(block["estimate"]) and block["low"] <= block["estimate"] <= block["high"]
    assert results["reference"]["available"] is False
    assert set(results["violations"][0]) >= {"violations_per_listed_visit", "deducted_without_records"}

    checked = subprocess.run(
        [sys.executable, str(REPRODUCE), str(synthetic_workspace), "--check", str(folder / "results.json")],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "OK" in checked.stdout

    for path in [folder / "report.md", *(folder / "tables").glob("*.csv")]:
        assert "0409201" not in path.read_text(), path  # synthetic facility IDs never reach the outputs

    again = cli("analysis", "--protocol", protocol, "--workspace", synthetic_workspace)
    assert again.returncode == 0 and "already exists" in again.stdout


def test_analysis_refuses_a_bad_release_id(synthetic_workspace: Path, tmp_path: Path):
    protocol = tmp_path / "historical-test.toml"
    protocol.write_text(PROTOCOL)
    result = cli("analysis", "--protocol", protocol, "--release", "../x", "--workspace", synthetic_workspace)
    assert result.returncode == 2


def test_protocol_years_must_nest(tmp_path: Path):
    path = tmp_path / "bad.toml"
    path.write_text(PROTOCOL.replace("panel_start = 2018", "panel_start = 2017"))
    with pytest.raises(CommandError):
        load_analysis_protocol(path)


def test_cluster_errors_reduce_to_hc1_with_one_row_per_cluster():
    rng = np.random.default_rng(3)
    x = np.column_stack([np.ones(40), rng.normal(size=40)])
    y = x @ np.array([1.0, 2.0]) + rng.normal(size=40)
    beta, error = ols_clustered(y, x, np.arange(40))
    residual = y - x @ beta
    bread = np.linalg.inv(x.T @ x)
    hc1 = 40 / 38 * bread @ (x.T * residual**2) @ x @ bread
    assert np.allclose(error, np.sqrt(np.diag(hc1)))


def test_demean_removes_group_means():
    groups = np.array([0, 0, 1, 1, 1])
    values = np.array([1.0, 3.0, 2.0, 4.0, 6.0])
    assert np.allclose(demean(values, groups), [-1, 1, -2, 0, 2])


def test_reference_exports_match_their_manifest():
    """The earlier prototype's frozen exports that the shipped protocol compares against are intact."""
    protocol = load_analysis_protocol(ROOT / "protocols" / "historical-analysis-v1.toml")
    folder = protocol.reference_exports
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert {table["file"] for table in manifest["tables"]} == {"monthly_visits.csv", "score_distribution.csv"}
    for table in manifest["tables"]:
        data = (folder / table["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == table["sha256"]
        assert data.count(b"\n") - 1 == table["rows"]
