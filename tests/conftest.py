"""Shared fixtures: the demo inputs, an isolated workspace and a CLI runner with the test hooks on."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "tests" / "fixtures" / "demo" / "input_manifest.json"
CHECKER = ROOT / "docs" / "implementation" / "check_examples.py"


def anchors(path: Path) -> set[str]:
    """The heading anchors GitHub gives a Markdown file: lower case, punctuation dropped, spaces as hyphens."""
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
    heads = re.findall(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.M)
    return {re.sub(r"[^\w\- ]", "", head.lower()).replace(" ", "-") for head in heads}


def hook_env(clock: str | None = None, failpoint: str | None = None, **extra) -> dict:
    env = {
        key: value for key, value in os.environ.items() if key not in ("WAKE_CLOCK", "WAKE_FAILPOINT", "WAKE_FAKE_LIVE")
    }
    env["WAKE_TEST_HOOKS"] = "1"
    if clock:
        env["WAKE_CLOCK"] = clock
    if failpoint:
        env["WAKE_FAILPOINT"] = failpoint
    env.update(extra)
    return env


def cli(*args, clock: str | None = None, failpoint: str | None = None, **extra) -> subprocess.CompletedProcess:
    """Run the real CLI in a subprocess (failpoints exit the process, so tests never fire them in-process)."""
    return subprocess.run(
        [sys.executable, "-m", "wake_inspections.cli", *map(str, args)],
        env=hook_env(clock, failpoint, **extra),
        capture_output=True,
        text=True,
        timeout=600,
        cwd=ROOT,
    )


def receipts(workspace: Path) -> list[dict]:
    folder = workspace / "private" / "receipts"
    found = [json.loads((p / "run.json").read_text()) for p in folder.iterdir() if (p / "run.json").is_file()]
    return sorted(found, key=lambda r: (r.get("run_seq") or 0, r["started_at_utc"]))


def kept_approvals(workspace: Path, command: str) -> list[bytes]:
    """The approval files that runs of one command kept in their receipts (docs/decisions/D-017)."""
    folder = workspace / "private" / "receipts"
    return [
        (p / "approval.json").read_bytes()
        for p in sorted(folder.iterdir())
        if (p / "approval.json").is_file() and json.loads((p / "run.json").read_text()).get("command") == command
    ]


@pytest.fixture(autouse=True)
def roomy_disk(monkeypatch):
    """Tests do not depend on the free space of the disk they run on (P-020): commands and in-process checks see
    1 TB free unless a test sets WAKE_FREE_BYTES itself."""
    monkeypatch.setenv("WAKE_TEST_HOOKS", "1")
    monkeypatch.setenv("WAKE_FREE_BYTES", str(10**12))


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    return tmp_path / "ws"


@pytest.fixture(scope="session")
def export_dir(tmp_path_factory) -> Path:
    """The checker's exported fixtures and expected results (generated once per session)."""
    target = tmp_path_factory.mktemp("export") / "fixtures"
    subprocess.run([sys.executable, str(CHECKER), "--export", str(target)], check=True, capture_output=True, cwd=ROOT)
    return target


@pytest.fixture(scope="session")
def demo_workspace(tmp_path_factory) -> Path:
    """A workspace with one fixture run of the demo (built once, copied by tests that change it)."""
    target = tmp_path_factory.mktemp("demo") / "ws"
    result = cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", target)
    assert result.returncode == 0, result.stderr
    return target


@pytest.fixture
def demo_copy(demo_workspace: Path, tmp_path: Path) -> Path:
    target = tmp_path / "demo-copy"
    shutil.copytree(demo_workspace, target)
    return target
