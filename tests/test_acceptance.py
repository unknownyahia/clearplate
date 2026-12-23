"""The reference checker's acceptance steps against the installed CLI (docs/implementation/check_examples.py)."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from conftest import CHECKER, ROOT


@pytest.mark.acceptance
@pytest.mark.parametrize("step", ["step1", "step2", "step3", "step4", "step9", "step10"])
def test_acceptance_step(step):
    executable = shutil.which("wake-inspections") or str(ROOT / ".venv" / "bin" / "wake-inspections")
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--accept", step, "--cli", executable],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=1800,
    )
    output = (result.stdout + result.stderr).splitlines()
    summary = [line for line in output if "checks passed" in line]
    assert result.returncode == 0, "\n".join(line for line in output if "FAIL" in line)[-4000:]
    assert summary and summary[-1].endswith(", 0 failed")
