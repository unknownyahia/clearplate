"""The scheduled cycle: when it captures, seals and labels (CONTRACTS section 3, Scheduling)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from conftest import ROOT, cli, receipts
from test_live import fake_feeds
from wake_inspections.cycle import last_capture, make_plan, upcoming_origin
from wake_inspections.research.protocol import load_protocol
from wake_inspections.util import parse_utc

V1 = load_protocol(ROOT / "protocols" / "wake-next-routine-v1.toml")


def at(text: str):
    return parse_utc(text)


def test_upcoming_origin_is_next_month_in_new_york():
    assert upcoming_origin(at("2026-12-30T07:17:00Z"), V1) == date(2027, 1, 1)
    assert upcoming_origin(at("2027-01-01T03:00:00Z"), V1) == date(2027, 1, 1)  # still 31 December in New York
    assert upcoming_origin(at("2027-01-01T06:00:00Z"), V1) == date(2027, 2, 1)


def test_plan_captures_weekly_and_never_inside_a_scoring_window(tmp_path: Path):
    folder = tmp_path / "research"
    week_old, fresh = at("2026-12-22T12:00:00Z"), at("2026-12-29T19:00:00Z")
    assert make_plan(at("2026-12-27T07:17:00Z"), fresh, None, None).capture is False
    assert make_plan(at("2026-12-29T07:17:00Z"), week_old, None, None).capture is True
    assert make_plan(at("2026-12-29T07:17:00Z"), None, None, None).capture is True

    # the day before the window opens (2026-12-31T05:00Z): refresh unless a capture is under 20 hours old
    assert make_plan(at("2026-12-30T07:17:00Z"), at("2026-12-29T07:00:00Z"), V1, folder).capture is True
    assert make_plan(at("2026-12-30T07:17:00Z"), fresh, V1, folder).capture is False

    inside = make_plan(at("2026-12-31T07:17:00Z"), week_old, V1, folder)
    assert inside.capture is False and inside.score is True and inside.origin == date(2027, 1, 1)
    late = make_plan(at("2027-01-01T04:40:00Z"), week_old, V1, folder)  # 23:40 in New York, window open to 23:45
    assert late.score is True and late.capture is False
    closed = make_plan(at("2027-01-01T04:50:00Z"), week_old, V1, folder)
    assert closed.score is False and closed.capture is True
    summer = make_plan(at("2027-06-30T05:00:00Z"), fresh, V1, folder)  # daylight saving time: window from 04:00Z
    assert summer.score is True and summer.origin == date(2027, 7, 1)


def test_plan_skips_sealed_origins_and_labels_mature_ones(tmp_path: Path):
    folder = tmp_path / "research"
    sealed = folder / "origins" / "2027-01-01"
    sealed.mkdir(parents=True)
    (sealed / "score_receipt.json").write_text("{}")
    assert make_plan(at("2026-12-31T12:00:00Z"), None, V1, folder).score is False
    # labels for 2027-01-01 mature at local midnight on 28 July 2027 (horizon 180 days plus 28 days of grace)
    assert make_plan(at("2027-07-28T03:59:00Z"), None, V1, folder).label == ()
    assert make_plan(at("2027-07-28T04:00:00Z"), None, V1, folder).label == (date(2027, 1, 1),)
    (sealed / "labels.parquet").write_bytes(b"")
    assert make_plan(at("2027-07-29T00:00:00Z"), None, V1, folder).label == ()


def test_last_capture_counts_completed_live_runs_only(tmp_path: Path):
    for name, receipt in {
        "a": {"command": "run", "profile": "live", "exit_code": 0, "started_at_utc": "2026-12-20T10:00:00Z"},
        "b": {"command": "run", "profile": "live", "exit_code": 3, "started_at_utc": "2026-12-21T10:00:00Z"},
        "c": {"command": "run", "profile": "replay", "exit_code": 0, "started_at_utc": "2026-12-22T10:00:00Z"},
        "d": {"command": "run", "profile": "live", "exit_code": 0, "started_at_utc": "not a time"},
    }.items():
        folder = tmp_path / "private" / "receipts" / name
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps(receipt))
    (tmp_path / "private" / "receipts" / "e").mkdir()
    (tmp_path / "private" / "receipts" / "e" / "run.json").write_text("{not json")
    assert last_capture(tmp_path) == at("2026-12-20T10:00:00Z")
    assert last_capture(tmp_path / "missing") is None


def test_cycle_captures_then_waits_a_week(tmp_path: Path):
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    first = cli("cycle", "--workspace", workspace, clock="2026-12-23T08:17:00Z", WAKE_FAKE_LIVE=str(feeds))
    assert first.returncode == 0, first.stderr
    assert "cycle: capture" in first.stdout and "no registered protocol" in first.stdout
    runs = receipts(workspace)
    assert [(r["command"], r["profile"], r["status"]) for r in runs] == [("run", "live", "COMPLETED")]

    again = cli("cycle", "--workspace", workspace, clock="2026-12-24T08:17:00Z", WAKE_FAKE_LIVE=str(feeds))
    assert again.returncode == 0 and "nothing due" in again.stdout
    assert len(receipts(workspace)) == 1

    week = cli("cycle", "--workspace", workspace, clock="2026-12-30T08:17:00Z", WAKE_FAKE_LIVE=str(feeds))
    assert week.returncode == 0 and "cycle: capture" in week.stdout
    assert [r["status"] for r in receipts(workspace)] == ["COMPLETED", "NO_CHANGE"]  # unchanged sources still count
    after = cli("cycle", "--workspace", workspace, clock="2026-12-31T08:17:00Z", WAKE_FAKE_LIVE=str(feeds))
    assert after.returncode == 0 and "nothing due" in after.stdout


def test_prospective_features_need_visit_history(tmp_path: Path):
    """A live workspace starts in snapshot_local key mode, which records no visit history (CONTRACTS section 7)."""
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    captured = cli(
        "run", "--profile", "live", "--workspace", workspace, clock="2026-12-23T08:17:00Z", WAKE_FAKE_LIVE=str(feeds)
    )
    assert captured.returncode == 0, captured.stderr
    v1 = ROOT / "protocols" / "wake-next-routine-v1.toml"
    refused = cli(
        "research",
        "features",
        "--protocol",
        v1,
        "--origin",
        "2027-01-01",
        "--workspace",
        workspace,
        clock="2026-12-24T08:17:00Z",
    )
    assert refused.returncode == 3 and "snapshot_local" in refused.stderr
    assert receipts(workspace)[-1]["reason_code"] == "NO_VISIT_HISTORY"
