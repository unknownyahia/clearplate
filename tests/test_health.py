"""Objective health measures and the problems they raise (CONTRACTS section 19)."""

from __future__ import annotations

import json
import shutil
from datetime import timedelta
from pathlib import Path

from conftest import ROOT, cli, receipts
from test_live import fake_feeds
from wake_inspections.health import health, weekly_run
from wake_inspections.util import parse_utc

V1 = ROOT / "protocols" / "wake-next-routine-v1.toml"


def at(text: str):
    return parse_utc(text)


def receipt(root: Path, name: str, **fields) -> Path:
    folder = root / "private" / "receipts" / name
    folder.mkdir(parents=True, exist_ok=True)
    document = {"command": "run", "profile": "live", "status": "COMPLETED", "exit_code": 0} | fields
    (folder / "run.json").write_text(json.dumps(document))
    return folder


def codes(findings: list[dict]) -> set[str]:
    return {f["code"] for f in findings}


def test_weekly_captures_follow_the_real_schedule():
    """The captures the cycle makes from 22 December 2026 meet Step 5's rule on 18 January, not 12 January
    (docs/problems/P-008-check-in-date-computed-by-hand.md)."""
    starts = [
        at("2026-12-22T12:20:29Z"),  # first live capture
        at("2026-12-22T13:49:34Z"),  # a manual capture the same day does not count as another week
        at("2026-12-29T07:17:00Z"),
        at("2027-01-04T19:47:00Z"),
        at("2027-01-11T19:47:00Z"),
    ]
    run = weekly_run(starts)
    assert len(run) == 4 and run[-1] - run[0] < timedelta(days=21)
    run = weekly_run([*starts, at("2027-01-18T19:47:00Z")])
    assert len(run) == 5 and run[-1] - run[0] >= timedelta(days=21)
    # a missed week starts the count again
    assert weekly_run([at("2027-01-01T00:00:00Z"), at("2027-01-07T00:00:00Z"), at("2027-01-20T00:00:00Z")]) == [
        at("2027-01-20T00:00:00Z")
    ]


def test_overdue_and_failing_captures_are_problems(tmp_path: Path):
    receipt(tmp_path, "a", started_at_utc="2027-01-01T08:00:00Z", ended_at_utc="2027-01-01T08:03:00Z")
    receipt(
        tmp_path,
        "b",
        started_at_utc="2027-01-07T20:00:00Z",
        ended_at_utc="2027-01-07T20:01:00Z",
        status="REJECTED",
        exit_code=3,
        reason_code="SOURCE_UNREACHABLE",
    )
    report = health(tmp_path, "wake-next-routine-v1", at("2027-01-08T08:00:00Z"))
    assert codes(report["problems"]) == {"CAPTURE_FAILING"}
    assert "SOURCE_UNREACHABLE" in report["problems"][0]["message"]
    assert report["captures"]["completed"] == 1 and report["captures"]["median_minutes"] == 3.0
    late = health(tmp_path, "wake-next-routine-v1", at("2027-01-10T08:00:01Z"))
    assert codes(late["problems"]) == {"CAPTURE_FAILING", "CAPTURE_OVERDUE"}


def test_interrupted_and_failed_runs_are_problems(tmp_path: Path):
    receipt(tmp_path, "a", started_at_utc="2027-01-01T08:00:00Z", ended_at_utc="2027-01-01T08:03:00Z")
    receipt(
        tmp_path,
        "b",
        command="publish",
        profile=None,
        status="STARTED",
        exit_code=None,
        started_at_utc="2027-01-02T08:00:00Z",
    )
    receipt(
        tmp_path,
        "c",
        command="research score",
        profile=None,
        status="FAILED",
        exit_code=4,
        reason_code="INTERNAL_ERROR",
        started_at_utc="2027-01-02T09:00:00Z",
        ended_at_utc="2027-01-02T09:00:05Z",
    )
    report = health(tmp_path, "wake-next-routine-v1", at("2027-01-03T08:00:00Z"))
    assert codes(report["problems"]) == {"RUN_INTERRUPTED", "LAST_RUN_FAILED"}
    # a later success of the same command clears the failure
    receipt(
        tmp_path,
        "d",
        command="research score",
        profile=None,
        started_at_utc="2027-01-02T10:00:00Z",
        ended_at_utc="2027-01-02T10:00:05Z",
    )
    assert codes(health(tmp_path, "wake-next-routine-v1", at("2027-01-03T08:00:00Z"))["problems"]) == {
        "RUN_INTERRUPTED"
    }


def test_missed_origins_and_overdue_labels_are_problems(tmp_path: Path):
    folder = tmp_path / "private" / "research" / "wake-next-routine-v1"
    folder.mkdir(parents=True)
    shutil.copy(V1, folder / "protocol.toml")
    (folder / "registration.json").write_text(json.dumps({"prospective_from": "2027-02-01"}))
    receipt(tmp_path, "a", started_at_utc="2027-02-27T08:00:00Z")
    sealed = folder / "origins" / "2027-02-01"
    sealed.mkdir(parents=True)
    (sealed / "score_receipt.json").write_text("{}")

    march = health(tmp_path, "wake-next-routine-v1", at("2027-03-02T08:00:00Z"))
    assert march["study"]["origins_expected"] == 2 and march["study"]["origins_missed"] == ["2027-03-01"]
    assert "ORIGIN_MISSED" in codes(march["problems"])

    # the 1 February origin's evidence cutoff is 28 August 2027; two days later its labels are overdue
    september = health(tmp_path, "wake-next-routine-v1", at("2027-08-31T08:00:00Z"))
    assert september["study"]["labels_overdue"] == ["2027-02-01"]
    (sealed / "labels.parquet").write_text("labelled")
    assert health(tmp_path, "wake-next-routine-v1", at("2027-08-31T08:00:00Z"))["study"]["labels_due"] == []


def test_a_healthy_live_workspace_exits_0_and_notes_what_is_due(tmp_path: Path):
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    for clock in (
        "2026-12-22T12:20:00Z",
        "2026-12-29T07:17:00Z",
        "2027-01-04T19:47:00Z",
        "2027-01-11T19:47:00Z",
        "2027-01-18T19:47:00Z",
    ):
        done = cli("run", "--profile", "live", "--workspace", workspace, clock=clock, WAKE_FAKE_LIVE=str(feeds))
        assert done.returncode == 0, done.stderr
    result = cli("health", "--workspace", workspace, "--json", clock="2027-01-19T07:00:00Z")
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["problems"] == []
    assert codes(report["notes"]) == {"STEP5_READY", "CANDIDATE_WAITING", "NO_CYCLE_RUNS"}
    assert report["weekly_captures"]["count"] == 5 and report["weekly_captures"]["key_promotion_ready"]
    stale = cli("health", "--workspace", workspace, clock="2027-02-01T07:00:00Z")
    assert stale.returncode == 1 and "problem CAPTURE_OVERDUE" in stale.stdout


def test_the_cycle_logs_its_health_and_notifies_on_a_problem(tmp_path: Path):
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    first = cli("cycle", "--workspace", workspace, clock="2026-12-23T08:17:00Z", WAKE_FAKE_LIVE=str(feeds))
    assert first.returncode == 0 and "cycle: no problems found" in first.stdout
    assert "notify" not in first.stderr
    (tmp_path / "broken").mkdir()
    broken = fake_feeds(
        tmp_path / "broken",
        {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]},
        {"violations": "SOURCE_UNREACHABLE"},
    )
    failed = cli("cycle", "--workspace", workspace, clock="2026-12-30T08:17:00Z", WAKE_FAKE_LIVE=str(broken))
    assert failed.returncode != 0
    assert "cycle: problem CAPTURE_FAILING" in failed.stdout
    assert "cycle: notify: 1 live capture(s) failed since the last successful one" in failed.stderr
    # the cycle records each of its runs, so a week without one is visible (P-015)
    assert "cycle: problem CYCLE_SILENT: the scheduled cycle last ran 2026-12-23T08:17:00Z, 7 days ago" in failed.stdout
    lines = [json.loads(line) for line in (workspace / "private" / "cycle_runs.jsonl").read_text().splitlines()]
    assert [(r["started_at_utc"], r["finished"], r["steps"]["capture"]) for r in lines] == [
        ("2026-12-23T08:17:00Z", True, True),
        ("2026-12-30T08:17:00Z", True, True),
    ]
    assert lines[0]["exit"] == 0 and lines[0]["problems"] == []
    assert lines[1]["exit"] != 0 and {"CAPTURE_FAILING", "CYCLE_SILENT"} <= set(lines[1]["problems"])


def test_a_stopped_schedule_is_a_problem(tmp_path: Path):
    """The health check measures the schedule itself, which cannot report its own absence
    (docs/problems/P-015-a-stopped-schedule-left-no-trace.md)."""
    receipt(tmp_path, "a", started_at_utc="2027-01-01T08:00:00Z", ended_at_utc="2027-01-01T08:03:00Z")
    assert "NO_CYCLE_RUNS" in codes(health(tmp_path, "wake-next-routine-v1", at("2027-01-02T08:00:00Z"))["notes"])
    log = tmp_path / "private" / "cycle_runs.jsonl"
    log.write_text(
        "\n".join(
            [
                json.dumps({"ended_at_utc": "2027-01-01T07:18:00Z", "exit": 0}),
                "not a record",
                json.dumps({"ended_at_utc": "2027-01-01T19:48:00Z", "exit": 0}),
            ]
        )
        + "\n"
    )
    fresh = health(tmp_path, "wake-next-routine-v1", at("2027-01-03T19:48:00Z"))
    assert "CYCLE_SILENT" not in codes(fresh["problems"])
    assert fresh["cycle"] == {
        "runs": 2,
        "runs_7d": 2,
        "last_utc": "2027-01-01T19:48:00Z",
        "age_days": 2.0,
        "last_exit": 0,
    }
    stopped = health(tmp_path, "wake-next-routine-v1", at("2027-01-03T19:48:01Z"))
    assert "CYCLE_SILENT" in codes(stopped["problems"])


def test_disk_headroom_warns_eight_weeks_before_run_stops(tmp_path: Path):
    """P-020: health weighs the free space against what a weekly capture adds, and run stops before the disk is full."""
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    live = {"WAKE_FAKE_LIVE": str(feeds)}
    first = cli("run", "--profile", "live", "--workspace", workspace, clock="2026-12-22T12:20:00Z", **live)
    assert first.returncode == 0, first.stderr

    def check(free: int) -> dict:
        result = cli(
            "health", "--workspace", workspace, "--json", clock="2026-12-23T07:00:00Z", WAKE_FREE_BYTES=str(free)
        )
        return json.loads(result.stdout)

    disk = check(10**12)["disk"]
    growth, floor = disk["weekly_growth_bytes"], disk["run_floor_bytes"]
    sources = [json.loads(p.read_text()) for p in (workspace / "private" / "receipts").glob("*/sources/*.json")]
    assert sum(s["bytes"] for s in sources if s["status"] == "ACCEPTED") < growth  # payloads plus their release
    for free, low in ((floor + 9 * growth, False), (floor + 7 * growth, True), (floor - 1, True)):
        assert ("DISK_LOW" in codes(check(free)["problems"])) is low, free
    summary = cli("health", "--workspace", workspace, clock="2026-12-23T07:00:00Z").stdout
    assert "disk: 1000.0 GB free; a weekly capture adds about" in summary

    tight = {"WAKE_FREE_BYTES": str(floor - 1)}
    refused = cli("run", "--profile", "live", "--workspace", workspace, clock="2026-12-29T07:17:00Z", **live, **tight)
    assert refused.returncode == 4
    last = receipts(workspace)[-1]
    assert last["status"] == "FAILED" and last["reason_code"] == "RESOURCE_LIMIT"
