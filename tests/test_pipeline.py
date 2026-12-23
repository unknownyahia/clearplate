"""The run command end to end: receipts, NO_CHANGE, the writer lock, failpoints, recovery and verify."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from conftest import DEMO, ROOT, cli, hook_env, receipts


def test_demo_run_writes_receipts_release_and_reports(demo_workspace: Path):
    run = receipts(demo_workspace)[-1]
    assert run["status"] == "COMPLETED" and run["exit_code"] == 0 and run["run_seq"] == 1
    assert run["clock_source"] == "system" and run["started_at_utc"] == "2024-02-05T12:00:00Z"
    pointer = json.loads((demo_workspace / "private" / "current.json").read_text())
    assert pointer["data_release_id"] == run["data_release_id"] == run["private_pointer_after"]
    release = demo_workspace / "private" / "releases" / run["data_release_id"]
    assert (release / "ready.json").is_file()
    monthly = (release / "reports" / "inspection_monthly.csv").read_text().splitlines()
    assert "2024-02,ALL,30,20,10,1920.00,96.0000,30,PARTIAL" in monthly
    sources = sorted((demo_workspace / "private" / "receipts" / run["run_id"] / "sources").glob("*.json"))
    assert [json.loads(p.read_text())["completeness_level"] for p in sources] == ["CORROBORATED"] * 3


def test_second_identical_run_is_no_change(demo_copy: Path):
    result = cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", demo_copy)
    assert result.returncode == 0
    run = receipts(demo_copy)[-1]
    assert run["status"] == "NO_CHANGE" and run["new_observations"] == 0
    assert run["private_pointer_before"] == run["private_pointer_after"]


def test_bad_arguments_exit_2(tmp_path: Path):
    assert cli("run", "--profile", "nope", "--workspace", tmp_path / "a").returncode == 2
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", blocker).returncode == 2
    assert cli("run", "--profile", "replay", "--workspace", tmp_path / "b").returncode == 2


def test_busy_lock_exits_75_with_a_skipped_receipt(demo_copy: Path):
    holder = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "wake_inspections.cli",
            "run",
            "--profile",
            "fixture",
            "--input-manifest",
            str(DEMO),
            "--workspace",
            str(demo_copy),
        ],
        env=hook_env(failpoint="hold_lock:6"),
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(100):
            if any(r["status"] == "STARTED" for r in receipts(demo_copy)):
                break
            time.sleep(0.1)
        busy = cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", demo_copy)
        assert busy.returncode == 75
        skipped = [r for r in receipts(demo_copy) if r["status"] == "SKIPPED_BUSY"]
        assert len(skipped) == 1 and skipped[0]["run_seq"] is None
    finally:
        assert holder.wait(timeout=120) == 0


def test_failpoint_then_recovery_discards_staging(tmp_path: Path):
    workspace = tmp_path / "ws"
    crashed = cli(
        "run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", workspace, failpoint="after_stage"
    )
    assert crashed.returncode == 70
    started = [r for r in receipts(workspace) if r["status"] == "STARTED"]
    assert len(started) == 1 and (workspace / "private" / "staging" / started[0]["run_id"]).is_dir()
    assert cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", workspace).returncode == 0
    last = receipts(workspace)[-1]
    assert last["recovered_runs"] == [{"action": "DISCARDED_STAGING", "run_id": started[0]["run_id"]}]
    assert not (workspace / "private" / "staging" / started[0]["run_id"]).exists()


def test_missing_ready_json_is_completed_by_the_next_run(tmp_path: Path):
    workspace = tmp_path / "ws"
    crashed = cli(
        "run",
        "--profile",
        "fixture",
        "--input-manifest",
        DEMO,
        "--workspace",
        workspace,
        failpoint="after_private_pointer",
    )
    assert crashed.returncode == 70
    pointer = json.loads((workspace / "private" / "current.json").read_text())
    release = workspace / "private" / "releases" / pointer["data_release_id"]
    assert not (release / "ready.json").exists()
    assert cli("run", "--profile", "fixture", "--input-manifest", DEMO, "--workspace", workspace).returncode == 0
    ready = json.loads((release / "ready.json").read_text())
    assert ready["repaired"] is True
    assert receipts(workspace)[-1]["recovered_runs"][0]["action"] == "COMPLETED_READINESS"


def test_verify_detects_a_corrupted_release(demo_copy: Path):
    release = json.loads((demo_copy / "private" / "current.json").read_text())["data_release_id"]
    assert cli("verify", "--release", release, "--channel", "private", "--workspace", demo_copy).returncode == 0
    report = demo_copy / "private" / "releases" / release / "reports" / "inspection_monthly.csv"
    report.chmod(0o644)
    report.write_text(report.read_text() + "tampered\n")
    result = cli("verify", "--release", release, "--channel", "private", "--workspace", demo_copy)
    assert result.returncode == 4 and "digest mismatch" in result.stderr
    assert cli("verify", "--release", "../../etc", "--channel", "private", "--workspace", demo_copy).returncode == 2
