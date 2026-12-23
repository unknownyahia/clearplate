"""Objective health of a workspace (CONTRACTS section 19), computed only from what its runs recorded.

``wake-inspections health`` reads receipts, pointers and the study folder. It takes no lock and changes nothing. It
reports measures and lists problems; it exits 1 when it finds a problem, so a script or the scheduled cycle can act
on it. The cycle runs the same check after every run and shows a notification on a problem, so a failed capture or
a missed scoring window never stays silent (docs/problems/P-009-scheduled-failures-were-silent.md). The cycle also
records each of its own runs, so a schedule that stopped shows up here as ``CYCLE_SILENT``
(docs/problems/P-015-a-stopped-schedule-left-no-trace.md). It measures the free space on the workspace's disk
against what a weekly capture adds, and reports ``DISK_LOW`` eight weeks before ``run`` would stop for lack of space
(docs/problems/P-020-the-disk-would-fill-before-the-study-ends.md).
"""

from __future__ import annotations

import json
import statistics
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .hooks import Hooks
from .util import parse_utc, read_json, utc_text

CAPTURE_OVERDUE = timedelta(days=8)  # the cycle captures every 6.5 days, at the first slot after that
CYCLE_LOG = Path("private") / "cycle_runs.jsonl"  # one line per cycle run, written by the cycle itself
CYCLE_SILENT_AFTER = timedelta(days=2)  # the cycle runs twice a day; two days without a run means it stopped
DISK_WARN_WEEKS = 8  # DISK_LOW once the space above the run floor holds fewer weekly captures than this (P-020)
GROWTH_CAPTURES = 4  # what a weekly capture adds is the mean of the latest four completed live captures
INTERRUPTED_AFTER = timedelta(hours=6)  # a run still STARTED this long after it began did not finish
LABEL_GRACE = timedelta(days=2)  # the cycle labels at its first run after an origin's evidence cutoff
WEEKLY_MIN_GAP = timedelta(days=6)  # captures at least this far apart count as weekly ...
WEEKLY_MAX_GAP = CAPTURE_OVERDUE  # ... and a longer gap breaks the run of weekly captures
KEY_PROMOTION_CAPTURES = 4  # CONTRACTS section 7: four consecutive corroborated weekly captures ...
KEY_PROMOTION_DAYS = 21  # ... spanning at least 21 days
GATE_B_WEEKLY_CAPTURES = 8  # playbook Step 2: eight consecutive weekly captures before the study is registered
RUN_FLOOR_BYTES = 2_000_000_000  # run refuses to start with less free space than this (RESOURCE_LIMIT, P-020)
EXIT_PROBLEMS = 1


@dataclass(frozen=True)
class Finding:
    code: str
    message: str

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


def run_receipts(root: Path) -> list[dict]:
    """Every readable run receipt of a workspace, oldest first, with its start, end and folder."""
    runs = []
    for path in (root / "private" / "receipts").glob("*/run.json"):
        try:
            receipt = read_json(path)
            receipt["_started"] = parse_utc(receipt["started_at_utc"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        receipt["_ended"] = parse_utc(receipt["ended_at_utc"]) if receipt.get("ended_at_utc") else None
        receipt["_folder"] = path.parent
        runs.append(receipt)
    return sorted(runs, key=lambda r: r["_started"])


def _days(delta: timedelta) -> float:
    return round(delta.total_seconds() / 86400, 2)


def weekly_run(starts: list[datetime]) -> list[datetime]:
    """The latest unbroken run of weekly captures: each at least 6 days after the one before, none more than 8."""
    run: list[datetime] = []
    for moment in starts:
        if not run:
            run = [moment]
        elif moment - run[-1] > WEEKLY_MAX_GAP:
            run = [moment]
        elif moment - run[-1] >= WEEKLY_MIN_GAP:
            run.append(moment)
    return run


def _captures(runs: list[dict], now: datetime, problems: list[Finding], notes: list[Finding]) -> dict:
    live = [
        r for r in runs if r.get("command") == "run" and r.get("profile") == "live" and r.get("exit_code") is not None
    ]
    done = [r for r in live if r["exit_code"] == 0]
    if not live:
        notes.append(Finding("NO_LIVE_CAPTURES", "this workspace has no live capture"))
        return {"completed": 0, "failed": 0}
    last = done[-1]["_started"] if done else None
    failing = [r for r in live if r["exit_code"] not in (0, 75) and (last is None or r["_started"] > last)]
    if failing:
        reasons = sorted({r.get("reason_code") or f"exit {r['exit_code']}" for r in failing})
        problems.append(
            Finding(
                "CAPTURE_FAILING",
                f"{len(failing)} live capture(s) failed since the last successful one ({', '.join(reasons)})",
            )
        )
    if last is None or now - last > CAPTURE_OVERDUE:
        since = f"since {utc_text(last)}" if last else "ever"
        problems.append(Finding("CAPTURE_OVERDUE", f"no successful live capture {since}"))
    starts = [r["_started"] for r in done]
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    minutes = [(r["_ended"] - r["_started"]).total_seconds() / 60 for r in done if r["_ended"]]
    return {
        "completed": len(done),
        "failed": sum(1 for r in live if r["exit_code"] not in (0, 75)),
        "last_utc": utc_text(last) if last else None,
        "age_days": _days(now - last) if last else None,
        "longest_gap_days": _days(max(gaps)) if gaps else None,
        "median_minutes": round(statistics.median(minutes), 1) if minutes else None,
    }


def live_capture_starts(runs: list[dict]) -> list[datetime]:
    """When each completed live capture started, oldest first: the evidence that Step 5 and Gate B count."""
    return [
        r["_started"]
        for r in runs
        if r.get("command") == "run" and r.get("profile") == "live" and r.get("exit_code") == 0
    ]


def _key_promotion(root: Path, runs: list[dict], protocol_id: str, notes: list[Finding]) -> dict:
    from .live import source_contract
    from .workspace import Workspace

    run = weekly_run(live_capture_starts(runs))
    span = _days(run[-1] - run[0]) if run else 0.0
    ready = len(run) >= KEY_PROMOTION_CAPTURES and span >= KEY_PROMOTION_DAYS
    modes = source_contract(Workspace(root))["key_modes"]
    registered = (root / "private" / "research" / protocol_id / "registration.json").is_file()
    if ready and modes.get("inspections") == "snapshot_local":
        notes.append(
            Finding(
                "STEP5_READY",
                f"{len(run)} weekly captures over {span:g} days: Step 5 can now decide the inspections key mode",
            )
        )
    elif len(run) >= GATE_B_WEEKLY_CAPTURES and modes.get("inspections") != "snapshot_local" and not registered:
        notes.append(
            Finding(
                "REGISTRATION_READY",
                f"{len(run)} weekly captures and inspections in {modes.get('inspections')} key mode: "
                f"{protocol_id} can be registered for the next origin, before its scoring window opens",
            )
        )
    return {
        "count": len(run),
        "first_utc": utc_text(run[0]) if run else None,
        "last_utc": utc_text(run[-1]) if run else None,
        "span_days": span,
        "needs": f"{KEY_PROMOTION_CAPTURES} over {KEY_PROMOTION_DAYS} days",
        "key_promotion_ready": ready,
        "registration_needs": GATE_B_WEEKLY_CAPTURES,
        "key_modes": modes,
    }


def _runs(runs: list[dict], now: datetime, problems: list[Finding]) -> dict:
    counts: dict[str, dict[str, int]] = {}
    newest: dict[str, dict] = {}
    for r in runs:
        name = r.get("command", "?") + (f" {r['profile']}" if r.get("profile") else "")
        counts.setdefault(name, {})
        counts[name][r.get("status", "?")] = counts[name].get(r.get("status", "?"), 0) + 1
        if r.get("status") != "SKIPPED_BUSY":
            newest[name] = r
        if r.get("status") == "STARTED" and now - r["_started"] > INTERRUPTED_AFTER:
            problems.append(Finding("RUN_INTERRUPTED", f"{name} started {utc_text(r['_started'])} and never finished"))
    for name, r in sorted(newest.items()):
        if name != "run live" and r.get("status") in ("FAILED", "REJECTED"):
            reason = r.get("reason_code") or f"exit {r.get('exit_code')}"
            problems.append(Finding("LAST_RUN_FAILED", f"the latest {name} ({utc_text(r['_started'])}) ended {reason}"))
    return {name: dict(sorted(by_status.items())) for name, by_status in sorted(counts.items())}


def cycle_runs(root: Path) -> list[dict]:
    """The cycle's own record of its runs, oldest first. A line that cannot be read is skipped."""
    path = root / CYCLE_LOG
    runs = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            entry = json.loads(line)
            entry["_ended"] = parse_utc(entry["ended_at_utc"])
        except (ValueError, KeyError, TypeError):
            continue
        runs.append(entry)
    return sorted(runs, key=lambda r: r["_ended"])


def _cycle(root: Path, now: datetime, problems: list[Finding], notes: list[Finding]) -> dict:
    """Whether the schedule itself is running: the alarm cannot live only inside the job it watches (P-015)."""
    runs = cycle_runs(root)
    if not runs:
        notes.append(Finding("NO_CYCLE_RUNS", "the scheduled cycle has not run in this workspace"))
        return {"runs": 0}
    last = runs[-1]
    if now - last["_ended"] > CYCLE_SILENT_AFTER:
        problems.append(
            Finding(
                "CYCLE_SILENT",
                f"the scheduled cycle last ran {utc_text(last['_ended'])}, {_days(now - last['_ended']):g} days ago",
            )
        )
    return {
        "runs": len(runs),
        "runs_7d": sum(1 for r in runs if now - r["_ended"] <= timedelta(days=7)),
        "last_utc": utc_text(last["_ended"]),
        "age_days": _days(now - last["_ended"]),
        "last_exit": last.get("exit"),
    }


def _public(root: Path, runs: list[dict], problems: list[Finding], notes: list[Finding]) -> dict:
    pointer = root / "public" / "current.json"
    status_path = root / "public" / "status.json"
    current = read_json(pointer) if pointer.is_file() else {}
    status = read_json(status_path) if status_path.is_file() else {}
    if status and status.get("last_attempt_status") not in (None, "OK"):
        problems.append(
            Finding(
                "PUBLIC_STATUS",
                f"public status is {status.get('last_attempt_status')} ({status.get('warning')})",
            )
        )
    candidate = None
    for r in reversed(runs):
        if r.get("command") == "run" and r.get("exit_code") == 0 and (r["_folder"] / "disclosure.json").is_file():
            try:
                candidate = read_json(r["_folder"] / "disclosure.json").get("public_release_id")
            except (OSError, ValueError):
                candidate = None
            break
    waiting = bool(candidate) and candidate != current.get("public_release_id")
    if waiting:
        notes.append(Finding("CANDIDATE_WAITING", f"public candidate {candidate} awaits a person's approval"))
    return {
        "public_release_id": current.get("public_release_id"),
        "published_at_utc": current.get("published_at_utc"),
        "status": status.get("last_attempt_status"),
        "warning": status.get("warning"),
        "data_vintage_utc": status.get("data_vintage_utc"),
        "newest_candidate": candidate,
        "candidate_waiting": waiting,
    }


def _months(first: date, last: date) -> list[date]:
    out, month = [], first.replace(day=1)
    while month <= last:
        out.append(month)
        month = (month + timedelta(days=32)).replace(day=1)
    return out


def _study(root: Path, protocol_id: str, now: datetime, problems: list[Finding]) -> dict:
    from .research.protocol import load_protocol

    folder = root / "private" / "research" / protocol_id
    frozen, registration = folder / "protocol.toml", folder / "registration.json"
    if not (frozen.is_file() and registration.is_file()):
        return {"protocol_id": protocol_id, "registered": False}
    protocol = load_protocol(frozen)
    start = read_json(registration).get("prospective_from")
    sealed = {o for o in _sealed(folder)}
    expected: list[date] = []
    if start:
        first = date.fromisoformat(start)
        candidates = _months(first, (now + timedelta(days=40)).date())
        expected = [o for o in candidates if o >= first and protocol.scoring_window(o)[1] <= now]
    missed = [o for o in expected if o not in sealed]
    for origin in missed:
        problems.append(Finding("ORIGIN_MISSED", f"no forecasts were sealed for {origin} before its window closed"))
    labelled = {o for o in sealed if (folder / "origins" / o.isoformat() / "labels.parquet").is_file()}
    due = sorted(o for o in sealed if now >= protocol.evidence_cutoff(o) and o not in labelled)
    overdue = [o for o in due if now >= protocol.evidence_cutoff(o) + LABEL_GRACE]
    for origin in overdue:
        problems.append(Finding("LABELS_OVERDUE", f"{origin} passed its evidence cutoff and has no labels"))
    return {
        "protocol_id": protocol_id,
        "registered": True,
        "prospective_from": start,
        "origins_expected": len(expected),
        "origins_sealed": len(sealed),
        "origins_missed": [o.isoformat() for o in missed],
        "labels_due": [o.isoformat() for o in due],
        "labels_overdue": [o.isoformat() for o in overdue],
    }


def _tree_bytes(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else 0


def capture_growth(root: Path, runs: list[dict]) -> int | None:
    """Bytes one weekly capture adds to the workspace: the payloads it stored first plus the private release it
    installed, as the mean of the latest four completed live captures; None before the first one. Receipts, research
    files and public bundles are left out: together they are under a tenth of a capture (P-020)."""
    payloads: set[str] = set()
    releases: set[str] = set()
    sizes = []
    for r in runs:
        if r.get("command") != "run" or r.get("profile") != "live" or r.get("status") != "COMPLETED":
            continue
        added = 0
        for path in sorted((r["_folder"] / "sources").glob("*.json")):
            try:
                source = read_json(path)
            except (OSError, ValueError):
                continue
            digest = source.get("payload_sha256")
            if source.get("status") == "ACCEPTED" and digest and digest not in payloads:
                payloads.add(digest)
                added += int(source.get("bytes") or 0)
        release = r.get("data_release_id")
        if release and release not in releases:
            releases.add(release)
            added += _tree_bytes(root / "private" / "releases" / release)
        sizes.append(added)
    return round(statistics.mean(sizes[-GROWTH_CAPTURES:])) if sizes else None


def _disk(root: Path, runs: list[dict], hooks: Hooks, problems: list[Finding]) -> dict:
    """Free space against growth: the warning comes eight weekly captures before run stops (P-020)."""
    free = hooks.free_bytes(root)
    growth = capture_growth(root, runs)
    weeks = round(max(free - RUN_FLOOR_BYTES, 0) / growth, 1) if growth else None
    if free < RUN_FLOOR_BYTES:
        problems.append(
            Finding(
                "DISK_LOW",
                f"{free / 1e9:.1f} GB free, under the {RUN_FLOOR_BYTES / 1e9:g} GB a run needs: captures stop until "
                "space is freed",
            )
        )
    elif weeks is not None and weeks < DISK_WARN_WEEKS:
        problems.append(
            Finding(
                "DISK_LOW",
                f"{free / 1e9:.1f} GB free: room for about {weeks:g} more weekly captures of {growth / 1e6:.0f} MB "
                f"before run stops at {RUN_FLOOR_BYTES / 1e9:g} GB",
            )
        )
    return {"free_bytes": free, "weekly_growth_bytes": growth, "weeks_left": weeks, "run_floor_bytes": RUN_FLOOR_BYTES}


def _sealed(folder: Path) -> list[date]:
    from .cycle import sealed_origins

    return sealed_origins(folder)


def health(root: Path, protocol_id: str, now: datetime, hooks: Hooks | None = None) -> dict:
    """Measures and findings for one workspace at ``now``."""
    runs = run_receipts(root)
    hooks = hooks or Hooks.from_env()
    problems: list[Finding] = []
    notes: list[Finding] = []
    report = {
        "schema_version": 1,
        "checked_at_utc": utc_text(now),
        "captures": _captures(runs, now, problems, notes),
        "weekly_captures": _key_promotion(root, runs, protocol_id, notes),
        "runs": _runs(runs, now, problems),
        "cycle": _cycle(root, now, problems, notes),
        "public": _public(root, runs, problems, notes),
        "study": _study(root, protocol_id, now, problems),
        "disk": _disk(root, runs, hooks, problems),
    }
    report["problems"] = [f.as_dict() for f in problems]
    report["notes"] = [f.as_dict() for f in notes]
    return report


def summary_lines(report: dict) -> list[str]:
    c, w = report["captures"], report["weekly_captures"]
    lines = [f"health {report['checked_at_utc']}"]
    if c.get("completed"):
        lines.append(
            f"captures: {c['completed']} completed, {c['failed']} failed; last {c['last_utc']} "
            f"({c['age_days']} days ago); longest gap {c['longest_gap_days']} days; median {c['median_minutes']} min"
        )
    lines.append(
        f"weekly captures: {w['count']} over {w['span_days']:g} days (Step 5 needs {w['needs']}, registration "
        f"{w['registration_needs']}); inspections key mode {w['key_modes'].get('inspections')}"
    )
    y = report["cycle"]
    if y["runs"]:
        lines.append(
            f"cycle: {y['runs_7d']} runs in the last 7 days; last {y['last_utc']} ({y['age_days']:g} days ago), "
            f"exit {y['last_exit']}"
        )
    p, s = report["public"], report["study"]
    if p["public_release_id"]:
        lines.append(f"public: {p['public_release_id']} published {p['published_at_utc']}, status {p['status']}")
    if s["registered"]:
        lines.append(
            f"study {s['protocol_id']}: {s['origins_sealed']} sealed of {s['origins_expected']} expected; "
            f"labels due {len(s['labels_due'])}"
        )
    else:
        lines.append(f"study {s['protocol_id']}: not registered yet")
    d = report["disk"]
    disk = f"disk: {d['free_bytes'] / 1e9:.1f} GB free"
    if d["weekly_growth_bytes"]:
        disk += (
            f"; a weekly capture adds about {d['weekly_growth_bytes'] / 1e6:.0f} MB, room for about "
            f"{d['weeks_left']:g} more before run stops at {d['run_floor_bytes'] / 1e9:g} GB"
        )
    lines.append(disk)
    lines += [f"problem {f['code']}: {f['message']}" for f in report["problems"]]
    lines += [f"note {f['code']}: {f['message']}" for f in report["notes"]]
    if not report["problems"]:
        lines.append("no problems found")
    return lines


def health_command(workspace: str, protocol_id: str, as_json: bool) -> int:
    from .errors import usage

    root = Path(workspace).expanduser()
    if not (root / "private").is_dir():
        raise usage(f"{workspace} is not a workspace")
    hooks = Hooks.from_env()
    report = health(root, protocol_id, hooks.now(), hooks)
    if as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for line in summary_lines(report):
            print(line, file=sys.stdout)
    return EXIT_PROBLEMS if report["problems"] else 0
