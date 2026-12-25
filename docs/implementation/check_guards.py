"""Check that every guard still catches the mistake it guards against (docs/PRINCIPLES.md, principle 1).

    uv run python docs/implementation/check_guards.py

Each entry below reintroduces one recorded mistake in a scratch copy of the repository and runs the test that is
meant to catch it. The test must fail. The script exits 1 if any guard misses its mistake, and 2 if the text it
changes is no longer in the file: then update the entry together with the code it guards. Run it whenever a guard
or the code it guards changes; it takes under a minute and does not touch the repository.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

MUTATIONS = [
    (
        "P-006 placeholder in a command block",
        "README.md",
        "uv run wake-inspections health --workspace ~/ClearPlate/live",
        'git config user.email "<your_email>"\nuv run wake-inspections health --workspace ~/ClearPlate/live',
        "tests/test_docs.py::test_command_blocks_run_as_written",
    ),
    (
        "P-007 runtime update without rebuilding the package",
        "README.md",
        " --reinstall-package wake-inspections\n   mkdir",
        "\n   mkdir",
        "tests/test_docs.py::test_runtime_updates_rebuild_the_package",
    ),
    (
        "P-010 a command missing from the figure",
        "docs/architecture/source/views.py",
        "cycle · health · verify",
        "cycle · verify",
        "tests/test_docs.py::test_every_command_is_documented",
    ),
    (
        "Links: a broken link between documents",
        "docs/PRINCIPLES.md",
        "[RELATED_WORK.md](RELATED_WORK.md)",
        "[RELATED_WORK.md](RELATED-WORK.md)",
        "tests/test_docs.py::test_relative_links_resolve",
    ),
    (
        "Links: a link to a heading that does not exist",
        "docs/PRINCIPLES.md",
        "(RELATED_WORK.md#build-or-reuse)",
        "(RELATED_WORK.md#build-and-reuse)",
        "tests/test_docs.py::test_relative_links_resolve",
    ),
    (
        "P-008 weekly captures counted without the 6-day rule",
        "src/wake_inspections/health.py",
        "WEEKLY_MIN_GAP = timedelta(days=6)",
        "WEEKLY_MIN_GAP = timedelta(days=0)",
        "tests/test_health.py::test_weekly_captures_follow_the_real_schedule",
    ),
    (
        "P-009 the cycle stops notifying",
        "src/wake_inspections/cycle.py",
        '        notify("ClearPlate needs attention", messages[0] + more)',
        "        pass",
        "tests/test_health.py::test_the_cycle_logs_its_health_and_notifies_on_a_problem",
    ),
    (
        "P-015 the cycle stops recording its runs",
        "src/wake_inspections/cycle.py",
        "    if path.parent.is_dir():\n        with path.open",
        "    if False:\n        with path.open",
        "tests/test_health.py::test_the_cycle_logs_its_health_and_notifies_on_a_problem",
    ),
    (
        "P-015 a stopped schedule not reported",
        "src/wake_inspections/health.py",
        'if now - last["_ended"] > CYCLE_SILENT_AFTER:',
        'if now - last["_ended"] > CYCLE_SILENT_AFTER * 10:',
        "tests/test_health.py::test_a_stopped_schedule_is_a_problem",
    ),
    (
        "D-017 publish no longer keeps its approval file",
        "src/wake_inspections/public.py",
        '"publish", hooks)\n    try:\n        archive_approval(receipt.folder, approval_path, digest)\n',
        '"publish", hooks)\n    try:\n',
        "tests/test_public.py",
    ),
    (
        "D-017 rollback no longer keeps its approval file",
        "src/wake_inspections/public.py",
        '"rollback", hooks)\n    try:\n        archive_approval(receipt.folder, approval_path, digest)\n',
        '"rollback", hooks)\n    try:\n',
        "tests/test_public.py",
    ),
    (
        "D-017 approve-model no longer keeps its approval file",
        "src/wake_inspections/research/commands.py",
        '    archive_approval(session.receipt.folder, approval_path, digest)\n    check_approval(approval, "model"',
        '    check_approval(approval, "model"',
        "tests/test_research.py",
    ),
    (
        "D-017 register no longer keeps its approval file",
        "src/wake_inspections/research/commands.py",
        '    archive_approval(session.receipt.folder, approval_path, digest)\n    check_approval(approval, "protocol"',
        '    check_approval(approval, "protocol"',
        "tests/test_research.py",
    ),
    (
        "P-017 registration without the Gate B capture floor",
        "src/wake_inspections/research/commands.py",
        "if starts and weekly < GATE_B_WEEKLY_CAPTURES:",
        "if False:",
        "tests/test_research.py::test_registration_waits_for_its_evidence_floors",
    ),
    (
        "P-017 registration for any first origin",
        "src/wake_inspections/research/commands.py",
        "    if first != upcoming:\n",
        "    if False:\n",
        "tests/test_research.py::test_registration_waits_for_its_evidence_floors",
    ),
    (
        "P-017 registration without visit history",
        "src/wake_inspections/research/commands.py",
        '("SELECT count(*) FROM admissible_visit_versions").fetchone()[0]\n        if not history:',
        '("SELECT count(*) FROM admissible_visit_versions").fetchone()[0]\n        if False:',
        "tests/test_research.py::test_registration_waits_for_its_evidence_floors",
    ),
    (
        "P-017 registration without both models",
        "src/wake_inspections/research/commands.py",
        """raise usage(f"the approval's evidence names no {role}_model_version", "NO_REGISTERED_MODELS")""",
        "continue",
        "tests/test_research.py::test_registration_waits_for_its_evidence_floors",
    ),
    (
        "P-018 the backup leaves out the Step 5 decisions",
        "src/wake_inspections/backup.py",
        'chosen += [ws.private / "source_contract.json", ws.root / CYCLE_LOG]',
        "chosen += [ws.root / CYCLE_LOG]",
        "tests/test_backup.py::test_every_part_of_the_layout_is_backed_up_or_left_out_on_purpose",
    ),
    (
        "P-018 the backup leaves out the historical analysis",
        "src/wake_inspections/backup.py",
        '"receipts", "candidates", "analysis"):',
        '"receipts", "candidates"):',
        "tests/test_backup.py::test_every_part_of_the_layout_is_backed_up_or_left_out_on_purpose",
    ),
    (
        "P-019 a part drawn without the code that runs it",
        "docs/architecture/source/views.py",
        '    "m-health": ("wake_inspections.health:health", "wake_inspections.cycle:notify"),\n',
        "",
        "tests/test_docs.py::test_every_drawn_part_names_the_code_that_runs_it",
    ),
    (
        "P-019 a test hook missing from the contracts",
        "docs/implementation/CONTRACTS.md",
        "- `WAKE_FAKE_LIVE=<folder>` makes",
        "- With a folder, the fake live capture makes",
        "tests/test_docs.py::test_every_health_code_and_test_hook_is_documented",
    ),
    (
        "P-020 a run starts on a nearly full disk",
        "src/wake_inspections/pipeline.py",
        "if free < RUN_FLOOR_BYTES:",
        "if False:",
        "tests/test_health.py::test_disk_headroom_warns_eight_weeks_before_run_stops",
    ),
    (
        "P-020 no warning before runs stop",
        "src/wake_inspections/health.py",
        "elif weeks is not None and weeks < DISK_WARN_WEEKS:",
        "elif False:",
        "tests/test_health.py::test_disk_headroom_warns_eight_weeks_before_run_stops",
    ),
    (
        "P-021 a development result shown as the study's result",
        "src/wake_inspections/dashboard/app.py",
        "answered = result is not None and not development",
        "answered = result is not None",
        "tests/test_dashboard.py::test_a_development_result_is_not_shown_as_the_studys_answer",
    ),
    (
        "P-022 a chart axis in data order",
        "src/wake_inspections/dashboard/app.py",
        'x=alt.X(f"{x}:O", axis=alt.Axis(**axis), sort="ascending"),',
        'x=alt.X(f"{x}:O", axis=alt.Axis(**axis), sort=None),',
        "tests/test_dashboard.py::test_charts_order_their_axis_by_value",
    ),
    (
        "P-022 value labels in data order",
        "src/wake_inspections/dashboard/app.py",
        '.encode(x=alt.X(f"{x}:O", sort="ascending"), y=f"{y}:Q", text="label:N")',
        '.encode(x=alt.X(f"{x}:O", sort=None), y=f"{y}:Q", text="label:N")',
        "tests/test_dashboard.py::test_charts_order_their_axis_by_value",
    ),
    (
        "Process: a closed problem whose guard does not exist",
        "docs/problems/P-006-placeholder-ran-literally.md",
        "test_command_blocks_run_as_written`",
        "test_command_blocks_run_as_typed`",
        "tests/test_process.py::test_every_problem_goes_through_the_loop",
    ),
    (
        "Process: an alternative without its reason",
        "docs/decisions/D-002-page-the-county-layers.md",
        "Why not: Offset pages",
        "Offset pages",
        "tests/test_process.py::test_every_decision_keeps_its_why_and_why_not",
    ),
    (
        "Process: the index shows a stale status",
        "docs/problems/README.md",
        "| Identity (Step 5) | Open |",
        "| Identity (Step 5) | Closed |",
        "tests/test_process.py::test_logs_are_numbered_and_indexed",
    ),
    (
        "Process: an open problem without a due date",
        "docs/problems/P-012-restore-not-drilled-on-the-mac.md",
        "| Due | 30 January 2027, before the study is registered |\n",
        "",
        "tests/test_process.py::test_every_problem_goes_through_the_loop",
    ),
    (
        "P-023 no credit for the county under the pages",
        "src/wake_inspections/dashboard/app.py",
        '        left += f"<br>{ui.credit_note()}"',
        '        left += ""',
        "tests/test_dashboard.py::test_real_data_credits_the_county_on_every_page",
    ),
    (
        "P-023 no credit for the county in the sidebar",
        "src/wake_inspections/dashboard/app.py",
        "credit=county_data(bundle),",
        "credit=False,",
        "tests/test_dashboard.py::test_real_data_credits_the_county_on_every_page",
    ),
    (
        "P-023 synthetic data credited to the county",
        "src/wake_inspections/dashboard/app.py",
        'return d.data_class(bundle) != "synthetic"',
        "return True",
        "tests/test_dashboard.py::test_real_data_credits_the_county_on_every_page",
    ),
    (
        "P-024 a README count left behind",
        "README.md",
        "- **Engineering process.** 156 tests",
        "- **Engineering process.** 155 tests",
        "tests/test_docs.py::test_readme_counts_match_the_repository",
    ),
]


def main() -> int:
    scratch = Path(tempfile.mkdtemp(prefix="check-guards-")) / "repo"
    ignore = shutil.ignore_patterns(".venv", ".git", ".local", "__pycache__", ".pytest_cache", ".ruff_cache")
    shutil.copytree(REPO, scratch, ignore=ignore)
    env = {**os.environ, "PYTHONPATH": str(scratch / "src")}
    missed, stale = [], []
    try:
        for name, file, old, new, test in MUTATIONS:
            path = scratch / file
            original = path.read_text(encoding="utf-8")
            if original.count(old) != 1:
                stale.append(name)
                print(f"STALE  {name}: the text to change occurs {original.count(old)} times in {file}")
                continue
            path.write_text(original.replace(old, new), encoding="utf-8")
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-o", "addopts=", test],
                    cwd=scratch,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=900,
                )
            finally:
                path.write_text(original, encoding="utf-8")
            if result.returncode == 0:
                missed.append(name)
            print(f"{'MISSED' if result.returncode == 0 else 'CAUGHT'} {name}  [{test}]")
    finally:
        shutil.rmtree(scratch.parent, ignore_errors=True)
    print(f"{len(MUTATIONS) - len(missed) - len(stale)} of {len(MUTATIONS)} reintroduced mistakes caught")
    return 1 if missed else 2 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
