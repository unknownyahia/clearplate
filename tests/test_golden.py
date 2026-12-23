"""The package's own functions reproduce the golden groups (--compare) and the checker accepts them."""

from __future__ import annotations

import json
import subprocess
import sys

from conftest import CHECKER, ROOT
from wake_inspections.golden import compute


def test_golden_groups_match_expected(export_dir, tmp_path):
    result = compute(export_dir)
    expected = json.loads((export_dir / "expected.json").read_text())
    assert result["labels"]["outcomes"] == expected["labels"]["outcomes"]
    assert result["labels"]["evidence_cutoff_utc"] == expected["labels"]["evidence_cutoff_utc"]
    assert result["disclosure"] == expected["disclosure"]
    for name, group in expected["evaluation"].items():
        for key, value in group.items():
            assert (
                abs(result["evaluation"][name][key] - value) <= 1e-6
                if isinstance(value, float)
                else result["evaluation"][name][key] == value
            )
    output = tmp_path / "golden.json"
    output.write_text(json.dumps(result))
    checked = subprocess.run(
        [sys.executable, str(CHECKER), "--compare", str(output)], capture_output=True, text=True, cwd=ROOT
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "Compared 4 golden groups" in checked.stdout + checked.stderr


def test_brier_skill_weighting_example(export_dir):
    """Equal facility-month weighting +0.1270 against one row per visit -0.7931 on the same facilities."""
    evaluation = compute(export_dir)["evaluation"]
    values = sorted((g["facility_month_skill"], g["unique_visit_skill"]) for g in evaluation.values())
    assert any(abs(fm - 0.127036) < 1e-6 and abs(uv + 0.793103) < 1e-6 for fm, uv in values)
