"""Research lane: protocol clock, features, labels, models and the end-to-end development path."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pytest

from conftest import ROOT, cli, kept_approvals, receipts
from test_live import fake_feeds
from wake_inspections.research.evaluation import cluster_bootstrap, compare_group, make_splits
from wake_inspections.research.features import OriginInputs, availability_problems, compute_origin, facility_features
from wake_inspections.research.labels import adjudicate, material_gap
from wake_inspections.research.models import fit_logistic, fit_tree_model, sigmoid
from wake_inspections.research.protocol import load_protocol
from wake_inspections.synthetic import make_development_fixture

PROTOCOL = load_protocol(ROOT / "protocols" / "wake-next-routine-v1.toml")


def test_origin_clock():
    origin = date(2027, 1, 1)
    assert PROTOCOL.horizon(origin) == (date(2027, 1, 1), date(2027, 6, 29))
    assert PROTOCOL.evidence_cutoff(origin) == datetime(2027, 7, 28, 4, 0, tzinfo=UTC)
    start, end = PROTOCOL.scoring_window(origin)
    assert (start, end) == (datetime(2026, 12, 31, 5, 0, tzinfo=UTC), datetime(2027, 1, 1, 4, 45, tzinfo=UTC))
    assert PROTOCOL.lookback_start(origin) == date(2025, 1, 1)


def version(key, day, score="94.00", kind="ROUTINE", state="PRESENT", facility="f1", status="SCORED", seq=1):
    return {
        "visit_key": key,
        "version_seq": seq,
        "history_position": 1,
        "ready_at_utc": "2025-11-01T00:00:00Z",
        "state": state,
        "facility_id": facility,
        "event_date": day,
        "visit_type": kind,
        "score": score if status == "SCORED" else None,
        "score_status": status,
    }


def test_features_v1_rules():
    origin = date(2026, 1, 1)
    versions = [
        version("a", "2025-03-01", "90.00"),
        version("b", "2025-07-01", "94.00"),
        version("c", "2025-10-01", "96.00"),
        version("d", "2025-12-01", "98.00"),
        version("e", "2025-12-01", "92.00"),
        version("f", "2025-12-10", None, kind="FOLLOW_UP", status="BLANK"),
    ]
    values, families = facility_features(PROTOCOL, origin, versions)
    assert values["last_routine_score"] is None  # two different scores on the latest date: order unresolved
    assert values["days_since_routine"] == 31
    assert values["scored_routine_365d"] == 5 and values["followup_visits_365d"] == 1
    assert values["sd_score_365d"] is not None and values["score_trend"] is not None
    assert values["available_history_days"] == (origin - date(2025, 3, 1)).days
    assert "last_routine" in families["d"] and "window_365d" in families["a"]
    single, _ = facility_features(PROTOCOL, origin, [version("a", "2025-12-01")])
    assert single["sd_score_365d"] is None and single["score_trend"] is None and single["last_routine_score"] == 94.0


def test_eligibility_reasons_and_availability_validator():
    origin = date(2026, 1, 1)
    versions = [
        version("a", "2025-06-01", facility="returning"),
        version("b", "2022-06-01", facility="lapsed"),
        version("c", "2025-06-01", facility="gone"),
        version("d", "2025-06-01", facility="mixed", state="AMBIGUOUS"),
    ]
    inputs = OriginInputs(
        origin, versions, {"newcomer": "Restaurant"}, {"gone": date(2025, 9, 1)}, datetime(2025, 12, 31, 5, tzinfo=UTC)
    )
    eligibility, features, provenance = compute_origin(PROTOCOL, inputs)
    reasons = {row["facility_id"]: row["eligibility_reason"] for row in eligibility}
    assert reasons == {
        "returning": "ELIGIBLE",
        "gone": "CONFIRMED_EXIT",
        "mixed": "AMBIGUOUS_IDENTITY",
        "newcomer": "NO_SCORED_ROUTINE_IN_LOOKBACK",
    }
    assert availability_problems(features, provenance, origin, inputs.pin_time) == []
    future = [dict(row, latest_contributing_date="2026-01-05") for row in features]
    assert availability_problems(future, provenance, origin, inputs.pin_time)


def test_label_rules_core_cases():
    cutoff = datetime(2026, 7, 28, 4, tzinfo=UTC)
    common = {
        "horizon_start": date(2026, 1, 1),
        "horizon_end": date(2026, 6, 29),
        "cutoff": cutoff,
        "coverage_gap": False,
        "routine_types": ("ROUTINE",),
        "threshold_below": 96,
    }

    def v(key, day, score, state="PRESENT", seq=1, observed="2026-03-02T00:00:00Z", kind="ROUTINE", facility="f1"):
        return {
            "visit_key": key,
            "version_seq": seq,
            "state": state,
            "facility_id": facility,
            "event_date": day,
            "visit_type": kind,
            "score": score,
            "score_status": "SCORED" if score else "BLANK",
            "observed_at_utc": observed,
        }

    observed = adjudicate("f1", {"k": [v("k", "2026-03-01", "92.00")]}, [], **common)
    assert (observed["status"], observed["label"]) == ("OBSERVED", 1)
    absent = adjudicate(
        "f1", {"k": [v("k", "2026-03-01", "92.00"), v("k", "2026-03-01", "92.00", state="ABSENT", seq=2)]}, [], **common
    )
    assert absent["status"] == "UNRESOLVED_WITHDRAWAL"
    removal = {
        "assertion": "ADMIN_REMOVAL_VERIFIED",
        "visit_key": "k",
        "record_id": "r1",
        "recorded_at_utc": "2026-05-01T00:00:00Z",
    }
    kept = adjudicate(
        "f1",
        {"k": [v("k", "2026-03-01", "92.00"), v("k", "2026-03-01", "92.00", state="ABSENT", seq=2)]},
        [removal],
        **common,
    )
    assert (kept["status"], kept["label"], kept["evidence_record_ids"]) == ("OBSERVED", 1, ["r1"])
    late = adjudicate("f1", {"k": [v("k", "2026-03-01", "92.00", observed="2026-08-01T00:00:00Z")]}, [], **common)
    assert late["status"] == "NO_OBSERVED_VISIT"
    order = adjudicate("f1", {"k": [v("k", "2026-03-01", "92.00")], "m": [v("m", "2026-03-01", "99.00")]}, [], **common)
    assert order["status"] == "UNRESOLVED_ORDER"
    assert adjudicate("f1", {}, [], **{**common, "coverage_gap": True})["status"] == "COVERAGE_GAP"


def test_material_gap():
    origin, cutoff = datetime(2026, 1, 1, 5, tzinfo=UTC), datetime(2026, 2, 1, 5, tzinfo=UTC)
    weekly = [f"2026-01-{d:02d}T12:00:00Z" for d in (5, 12, 19, 26)]
    assert not material_gap(weekly, origin, cutoff, 14)
    assert material_gap(weekly[:1], origin, cutoff, 14)


def test_models_learn_and_bootstrap_is_reproducible():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(400, 1))
    y = (rng.random(400) < sigmoid(2 * x[:, 0])).astype(float)
    coef, _ = fit_logistic(x, y, c=10)
    assert coef[0] > 1.0
    rows = [{"last_routine_score": float(v), "origin_month": 1} for v in x[:, 0]]
    tree = fit_tree_model(rows, y, depth=2, min_leaf=50)
    assert len({round(p, 6) for p in tree.predict(rows)}) >= 2
    facilities = [f"f{i % 40}" for i in range(400)]
    first = cluster_bootstrap(facilities, np.full(400, 0.4), np.full(400, 0.5), y, 200, 7)
    assert first == cluster_bootstrap(facilities, np.full(400, 0.4), np.full(400, 0.5), y, 200, 7)


def test_compare_group_and_splits():
    rows = [
        {
            "facility_id": "a",
            "origin_date": "2026-01-01",
            "target_visit_key": "v1",
            "y": 1,
            "p_candidate": 0.8,
            "p_baseline": 0.5,
        },
        {
            "facility_id": "a",
            "origin_date": "2026-02-01",
            "target_visit_key": "v1",
            "y": 1,
            "p_candidate": 0.7,
            "p_baseline": 0.5,
        },
    ]
    group = compare_group(rows)
    assert group["facility_months"] == 2 and group["distinct_visits"] == 1
    assert group["facility_month_skill"] == pytest.approx(1 - ((0.04 + 0.09) / 2) / 0.25, abs=1e-6)
    origins = [f"{2020 + m // 12}-{m % 12 + 1:02d}-01" for m in range(30)]
    dev = [{"origin_date": o, "evidence_cutoff_utc": f"{int(o[:4]) + 1}-{o[5:7]}-01T00:00:00Z"} for o in origins]
    splits = make_splits(dev)
    assert splits["folds"] and splits["test_origins"]
    for fold in splits["folds"]:
        assert max(fold["train_origins"] + fold["calibration_origins"]) < fold["fit_date"]


@pytest.mark.slow
def test_development_path_end_to_end(tmp_path: Path):
    """Synthetic data -> release -> features and labels for 30 origins -> evaluate -> approve -> register -> score."""
    data = make_development_fixture(tmp_path / "data", facilities=60, seed=11, start=date(2019, 1, 1))
    workspace = tmp_path / "ws"
    assert cli("run", "--profile", "fixture", "--input-manifest", data, "--workspace", workspace).returncode == 0
    dev = ROOT / "protocols" / "wake-next-routine-dev.toml"
    clock = "2025-02-01T12:00:00Z"
    import subprocess
    import sys

    from conftest import hook_env

    script = (
        "import sys\n"
        "from wake_inspections.cli import build_parser, dispatch\n"
        "p = build_parser()\n"
        "for y in range(2021, 2024):\n"
        "    for m in range(1, 13):\n"
        "        o = f'{y}-{m:02d}-01'\n"
        "        for cmd in ('features', 'label'):\n"
        "            dispatch(p.parse_args(['research', cmd, '--protocol', sys.argv[1], '--origin', o,"
        " '--workspace', sys.argv[2]]))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script, str(dev), str(workspace)],
        env=hook_env(clock),
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=900,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    evaluated = cli("research", "evaluate", "--protocol", dev, "--workspace", workspace, clock=clock)
    assert evaluated.returncode == 0, evaluated.stderr
    summary = json.loads(evaluated.stdout)
    approvals = tmp_path / "approvals"
    approvals.mkdir()
    for role in ("candidate", "baseline"):
        (approvals / f"{role}.json").write_text(
            json.dumps(
                {
                    "approval_id": f"appr-{role}",
                    "approved_at_utc": clock,
                    "approver": "tester",
                    "candidate_id": summary[role],
                    "channel": "model",
                    "evidence": {},
                    "expected_previous_id": None,
                    "kind": "human",
                    "rollback_target": None,
                    "schema_version": 1,
                    "scope": ["shadow_scoring"],
                }
            )
        )
        assert (
            cli(
                "research",
                "approve-model",
                "--model",
                summary[role],
                "--approval",
                approvals / f"{role}.json",
                "--workspace",
                workspace,
                clock=clock,
            ).returncode
            == 0
        )
    (approvals / "protocol.json").write_text(
        json.dumps(
            {
                "approval_id": "appr-protocol",
                "approved_at_utc": clock,
                "approver": "tester",
                "candidate_id": "wake-next-routine-v1",
                "channel": "protocol",
                "evidence": {
                    "candidate_model_version": summary["candidate"],
                    "baseline_model_version": summary["baseline"],
                    "prospective_from": "2025-03-01",
                },
                "expected_previous_id": None,
                "kind": "human",
                "rollback_target": None,
                "schema_version": 1,
                "scope": ["prospective"],
            }
        )
    )
    v1 = ROOT / "protocols" / "wake-next-routine-v1.toml"
    assert (
        cli(
            "research",
            "register",
            "--protocol",
            v1,
            "--approval",
            approvals / "protocol.json",
            "--workspace",
            workspace,
            clock=clock,
        ).returncode
        == 0
    )
    # every approval file a run was given is kept with that run (docs/decisions/D-017)
    assert sorted(kept_approvals(workspace, "research approve-model")) == sorted(
        (approvals / f"{role}.json").read_bytes() for role in ("candidate", "baseline")
    )
    assert kept_approvals(workspace, "research register") == [(approvals / "protocol.json").read_bytes()]
    origin = ["--protocol", v1, "--origin", "2025-03-01", "--workspace", workspace]
    assert cli("research", "score", *origin, clock="2025-02-27T12:00:00Z").returncode == 3  # window not open
    cycled = cli("cycle", "--workspace", workspace, clock="2025-02-28T12:00:00Z")  # seals inside the window
    assert cycled.returncode == 0, cycled.stderr
    assert "seal forecasts for 2025-03-01" in cycled.stdout and "cycle: capture" not in cycled.stdout
    sealed = (
        workspace / "private" / "research" / "wake-next-routine-v1" / "origins" / "2025-03-01" / "score_receipt.json"
    ).read_text()
    assert cli("research", "score", *origin, clock="2025-02-28T13:00:00Z").returncode == 0
    assert (
        workspace / "private" / "research" / "wake-next-routine-v1" / "origins" / "2025-03-01" / "score_receipt.json"
    ).read_text() == sealed
    assert cli("research", "features", *origin, clock="2025-02-28T14:00:00Z").returncode == 0  # sealed: unchanged
    label = cli("research", "label", *origin, clock="2025-04-01T00:00:00Z")
    assert label.returncode == 3 and "mature" in label.stderr


def test_registration_waits_for_its_evidence_floors(tmp_path: Path):
    """The study is registered only once its preconditions hold, and the code checks them, not a person
    (docs/problems/P-017-the-first-origin-missed-a-gate-b-rule.md)."""
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    v1 = ROOT / "protocols" / "wake-next-routine-v1.toml"

    def capture(clock: str) -> None:
        done = cli("run", "--profile", "live", "--workspace", workspace, clock=clock, WAKE_FAKE_LIVE=str(feeds))
        assert done.returncode == 0, done.stderr

    def register(clock: str, evidence: dict) -> tuple[int, str | None]:
        approval = tmp_path / f"protocol-{clock[:10]}.json"
        approval.write_text(
            json.dumps(
                {
                    "approval_id": f"appr-protocol-{clock[:10]}",
                    "approved_at_utc": clock,
                    "approver": "tester",
                    "candidate_id": "wake-next-routine-v1",
                    "channel": "protocol",
                    "evidence": evidence,
                    "expected_previous_id": None,
                    "kind": "human",
                    "rollback_target": None,
                    "schema_version": 1,
                    "scope": ["prospective"],
                }
            )
        )
        result = cli(
            "research", "register", "--protocol", v1, "--approval", approval, "--workspace", workspace, clock=clock
        )
        return result.returncode, receipts(workspace)[-1].get("reason_code")

    # the cycle's real schedule: six weekly captures exist before the 1 February 2027 window opens
    for clock in ("2026-12-22T12:20:00Z", "2026-12-29T07:17:00Z", "2027-01-04T19:47:00Z", "2027-01-11T19:47:00Z"):
        capture(clock)
    for clock in ("2027-01-18T19:47:00Z", "2027-01-25T19:47:00Z"):
        capture(clock)
    assert register("2027-01-26T08:00:00Z", {"prospective_from": "2027-02-01"}) == (3, "TOO_FEW_WEEKLY_CAPTURES")
    assert register("2027-01-26T08:00:00Z", {}) == (2, "NO_FIRST_ORIGIN")
    for clock in ("2027-02-01T19:47:00Z", "2027-02-08T19:47:00Z"):
        capture(clock)
    # eight weekly captures, but the inspections key is still local to each capture: no history to forecast from
    assert register("2027-02-09T08:00:00Z", {"prospective_from": "2027-03-01"}) == (3, "NO_VISIT_HISTORY")
    assert register("2027-02-09T08:00:00Z", {"prospective_from": "2027-04-01"}) == (3, "FIRST_ORIGIN_NOT_NEXT")
    assert register("2027-02-28T06:00:00Z", {"prospective_from": "2027-03-01"}) == (3, "SCORING_WINDOW_OPEN")
    # Step 5 promotes the key and the next capture builds the history; the health check then says so
    (workspace / "private" / "source_contract.json").write_text(
        json.dumps({"key_modes": {"inspections": "natural_key"}})
    )
    capture("2027-02-15T19:47:00Z")
    health = json.loads(cli("health", "--workspace", workspace, "--json", clock="2027-02-16T07:00:00Z").stdout)
    assert "REGISTRATION_READY" in {note["code"] for note in health["notes"]}
    # a registration cannot be changed later, so it also needs both models
    assert register("2027-02-16T07:00:00Z", {"prospective_from": "2027-03-01"}) == (2, "NO_REGISTERED_MODELS")
    assert not (workspace / "private" / "research" / "wake-next-routine-v1" / "registration.json").exists()
