"""One scheduled cycle of the study (CONTRACTS section 3, Scheduling). Run it once or twice a day from launchd or cron.

Each run decides what is due and calls the CLI for every step, so each step keeps its own writer lock, receipt and
checks:

1. Capture (``run --profile live``) when the newest completed live capture is a week old, and once more on the day
   before a scoring window opens, so a forecast starts from fresh data. No capture starts inside a scoring window.
2. Seal the next origin's forecasts (``research score``) inside its scoring window, retrying while the writer lock
   is busy.
3. Label every sealed origin whose evidence cutoff has passed and that has no labels yet.

Scoring and labelling need a registered protocol; until then the cycle only captures. Captures stage public
candidates but never publish them: a person approves each public bundle.

After the steps, the cycle runs the health check (CONTRACTS section 19), writes its findings to the log and, on a
Mac, shows a notification when a step failed or the check found a problem, so no failure stays silent. Last, it adds
one line about the run to ``private/cycle_runs.jsonl``, so the health check can tell a schedule that stopped from one
with nothing to do.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .health import CYCLE_LOG, health, summary_lines
from .hooks import Hooks
from .research.protocol import Protocol, load_protocol
from .util import parse_utc, read_json, utc_text

CAPTURE_EVERY = timedelta(days=6, hours=12)  # a daily run captures weekly; labels need a capture every 14 days
REFRESH_AHEAD = timedelta(hours=36)  # the day before a scoring window opens ...
REFRESH_AGE = timedelta(hours=20)  # ... capture again unless a capture is this recent
SCORE_RETRIES = 6  # CONTRACTS section 3: retry every 10 minutes after exit 75
SCORE_RETRY_WAIT = 600.0
EXIT_BUSY = 75


@dataclass(frozen=True)
class Plan:
    capture: bool
    origin: date | None  # the upcoming origin of a registered protocol
    score: bool  # now is inside the origin's scoring window and the origin is not sealed
    label: tuple[date, ...]  # sealed origins whose labels are due
    reason: str


def last_capture(workspace: Path) -> datetime | None:
    """When the newest completed live capture started. A NO_CHANGE capture counts: it checked the sources."""
    newest = None
    for path in (workspace / "private" / "receipts").glob("*/run.json"):
        try:
            receipt = read_json(path)
            started = parse_utc(receipt["started_at_utc"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if receipt.get("command") == "run" and receipt.get("profile") == "live" and receipt.get("exit_code") == 0:
            newest = started if newest is None or started > newest else newest
    return newest


def upcoming_origin(now: datetime, protocol: Protocol) -> date:
    """The first day of the month after today's date in the protocol's time zone.

    On the last day of a month that is tomorrow, whose scoring window covers almost all of today.
    """
    today = now.astimezone(ZoneInfo(protocol.timezone)).date()
    return (today.replace(day=1) + timedelta(days=32)).replace(day=1)


def sealed_origins(folder: Path) -> list[date]:
    origins = []
    for receipt in sorted((folder / "origins").glob("*/score_receipt.json")):
        try:
            origins.append(date.fromisoformat(receipt.parent.name))
        except ValueError:
            continue
    return origins


def make_plan(now: datetime, captured_at: datetime | None, protocol: Protocol | None, folder: Path | None) -> Plan:
    stale = captured_at is None or now - captured_at >= CAPTURE_EVERY
    if protocol is None or folder is None:
        return Plan(stale, None, False, (), "no registered protocol: weekly captures only")
    origin = upcoming_origin(now, protocol)
    start, end = protocol.scoring_window(origin)
    inside = start <= now < end
    sealed = (folder / "origins" / origin.isoformat() / "score_receipt.json").is_file()
    ahead = not inside and now < start <= now + REFRESH_AHEAD
    refresh = ahead and (captured_at is None or now - captured_at >= REFRESH_AGE)
    due = tuple(
        o
        for o in sealed_origins(folder)
        if now >= protocol.evidence_cutoff(o) and not (folder / "origins" / o.isoformat() / "labels.parquet").is_file()
    )
    if inside:
        reason = f"inside the scoring window for {origin} ({utc_text(start)} to {utc_text(end)})"
    else:
        reason = f"next scoring window for {origin} opens {utc_text(start)}"
    return Plan(not inside and (stale or refresh), origin, inside and not sealed, due, reason)


def call(*args: str) -> int:
    return subprocess.call([sys.executable, "-m", "wake_inspections.cli", *args])


def applescript_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(title: str, message: str) -> None:
    """Log the message and, on a Mac, show it as a notification. A notification that cannot be shown is skipped."""
    print(f"cycle: notify: {message}", file=sys.stderr)
    if sys.platform != "darwin":
        return
    script = f"display notification {applescript_text(message)} with title {applescript_text(title)}"
    try:
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def record_run(root: Path, entry: dict) -> None:
    """Add one line about this run to the cycle's own log. A workspace that does not exist yet gets none."""
    path = root / CYCLE_LOG
    if path.parent.is_dir():
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")


def cycle_command(workspace: str, protocol_id: str, retry_wait: float = SCORE_RETRY_WAIT) -> int:
    hooks = Hooks.from_env()
    now = hooks.now()
    root = Path(workspace).expanduser()
    folder = root / "private" / "research" / protocol_id
    frozen = folder / "protocol.toml"
    protocol = load_protocol(frozen) if (folder / "registration.json").is_file() and frozen.is_file() else None
    captured_at = last_capture(root)
    plan = make_plan(now, captured_at, protocol, folder if protocol else None)
    print(f"cycle {utc_text(now)}: newest capture {utc_text(captured_at) if captured_at else 'none'}; {plan.reason}")
    outcome = {"exit": None, "problems": []}
    try:
        outcome["exit"] = _run_steps(root, protocol_id, frozen, plan, retry_wait, hooks, outcome)
        return outcome["exit"]
    finally:
        record_run(
            root,
            {
                "started_at_utc": utc_text(now),
                "ended_at_utc": utc_text(hooks.now()),
                "finished": outcome["exit"] is not None,
                "exit": outcome["exit"],
                "steps": {
                    "capture": plan.capture,
                    "score": plan.origin.isoformat() if plan.score and plan.origin else None,
                    "label": [o.isoformat() for o in plan.label],
                },
                "problems": outcome["problems"],
            },
        )


def _run_steps(
    root: Path, protocol_id: str, frozen: Path, plan: Plan, retry_wait: float, hooks: Hooks, outcome: dict
) -> int:
    worst = 0

    if plan.capture:
        print("cycle: capture")
        code = call("run", "--profile", "live", "--workspace", str(root))
        if code != 0:
            print(f"cycle: capture ended with exit {code}; the next run tries again", file=sys.stderr)
            worst = max(worst, code)

    if plan.score and plan.origin is not None:
        for attempt in range(1, SCORE_RETRIES + 1):
            print(f"cycle: seal forecasts for {plan.origin} (attempt {attempt})")
            code = call(
                "research",
                "score",
                "--protocol",
                str(frozen),
                "--origin",
                plan.origin.isoformat(),
                "--workspace",
                str(root),
            )
            if code != EXIT_BUSY or attempt == SCORE_RETRIES:
                break
            time.sleep(retry_wait)
        if code != 0:
            print(f"cycle: sealing {plan.origin} ended with exit {code}", file=sys.stderr)
            worst = max(worst, code)

    for origin in plan.label:
        print(f"cycle: label {origin}")
        code = call(
            "research", "label", "--protocol", str(frozen), "--origin", origin.isoformat(), "--workspace", str(root)
        )
        if code != 0:
            print(f"cycle: labelling {origin} ended with exit {code}", file=sys.stderr)
            worst = max(worst, code)

    if not (plan.capture or plan.score or plan.label):
        print("cycle: nothing due")

    report = health(root, protocol_id, hooks.now(), hooks)
    outcome["problems"] = [p["code"] for p in report["problems"]]
    for line in summary_lines(report)[1:]:
        print(f"cycle: {line}")
    if worst or report["problems"]:
        messages = [p["message"] for p in report["problems"]] or [f"a step ended with exit {worst}"]
        more = f" (and {len(messages) - 1} more)" if len(messages) > 1 else ""
        notify("ClearPlate needs attention", messages[0] + more)
    return worst
