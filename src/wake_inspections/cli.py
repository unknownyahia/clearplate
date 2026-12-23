"""Command-line entry point: ``wake-inspections`` (CONTRACTS section 3)."""

from __future__ import annotations

import argparse
import sys

from . import PRODUCT_NAME, __version__
from .catalog import Catalog
from .errors import EXIT_INTEGRITY, CommandError
from .hooks import Hooks
from .release import verify_folder
from .workspace import RunReceipt, Workspace, WriterLock, check_release_id, internal_failure


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wake-inspections",
        description=f"{PRODUCT_NAME}: Wake County food-inspection capture, history, research and public release.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="capture or replay inputs and build a release")
    run.add_argument("--profile", required=True, choices=("fixture", "replay", "live"))
    run.add_argument("--input-manifest")
    run.add_argument("--workspace", required=True)

    publish = sub.add_parser("publish", help="promote a staged public candidate")
    publish.add_argument("--candidate", required=True)
    publish.add_argument("--approval", required=True)
    publish.add_argument("--workspace", required=True)

    rollback = sub.add_parser("rollback", help="repoint public/current.json to an earlier bundle")
    rollback.add_argument("--channel", required=True, choices=("public",))
    rollback.add_argument("--release", required=True)
    rollback.add_argument("--approval", required=True)
    rollback.add_argument("--workspace", required=True)

    verify = sub.add_parser("verify", help="re-hash a release and repeat its structural checks")
    verify.add_argument("--release", required=True)
    verify.add_argument("--channel", required=True, choices=("private", "public"))
    verify.add_argument("--workspace", required=True)

    dashboard = sub.add_parser("dashboard", help="start the Streamlit dashboard over public/ (read-only)")
    dashboard.add_argument("--workspace", required=True)
    dashboard.add_argument("--port", type=int, default=8501)

    research = sub.add_parser("research", help="study commands")
    rsub = research.add_subparsers(dest="research_command", required=True)
    register = rsub.add_parser("register", help="freeze a protocol")
    register.add_argument("--protocol", required=True)
    register.add_argument("--approval", required=True)
    register.add_argument("--workspace", required=True)
    for name, text in (
        ("features", "eligibility, features and provenance for one origin"),
        ("score", "features plus both registered models' predictions, sealed in one batch"),
        ("label", "labels at the protocol's evidence cutoff"),
    ):
        command = rsub.add_parser(name, help=text)
        command.add_argument("--protocol", required=True)
        command.add_argument("--origin", required=True)
        command.add_argument("--workspace", required=True)
    evaluate = rsub.add_parser("evaluate", help="development splits, comparators, candidates and metrics")
    evaluate.add_argument("--protocol", required=True)
    evaluate.add_argument("--workspace", required=True)
    approve = rsub.add_parser("approve-model", help="record a model approval (shadow scoring) in the registry")
    approve.add_argument("--model", required=True)
    approve.add_argument("--approval", required=True)
    approve.add_argument("--workspace", required=True)

    analysis = sub.add_parser("analysis", help="historical analysis of a private release (Step 6)")
    analysis.add_argument("--protocol", required=True)
    analysis.add_argument("--release")
    analysis.add_argument("--workspace", required=True)

    cycle = sub.add_parser("cycle", help="one scheduled cycle: weekly capture, monthly sealing, due labels")
    cycle.add_argument("--workspace", required=True)
    cycle.add_argument("--protocol-id", default="wake-next-routine-v1")

    health = sub.add_parser("health", help="measure a workspace's runs and list its problems (read-only)")
    health.add_argument("--workspace", required=True)
    health.add_argument("--protocol-id", default="wake-next-routine-v1")
    health.add_argument("--json", action="store_true", help="print the full report as JSON")

    backup = sub.add_parser("backup", help="copy what a restore needs to DIR")
    backup.add_argument("--to", required=True)
    backup.add_argument("--workspace", required=True)

    restore = sub.add_parser("restore", help="rebuild a workspace from a backup and check it")
    restore.add_argument("--from", dest="source", required=True)
    restore.add_argument("--workspace", required=True)
    return parser


def verify_command(workspace: str, release: str, channel: str) -> int:
    hooks = Hooks.from_env()
    ws = Workspace.open(workspace, must_exist=True)
    check_release_id(release)
    folder = ws.release_dir(release) if channel == "private" else ws.public_dir(release)
    receipt = RunReceipt(ws, "verify", channel, hooks, hooks.now())
    lock = WriterLock(ws)
    if not lock.acquire():
        raise receipt.skipped_busy()
    catalog = Catalog(ws.catalog_path, ws.staging(receipt.run_id) / "tmp")
    try:
        receipt["run_seq"] = catalog.register_run(receipt.run_id, "verify", channel, receipt["started_at_utc"])
        receipt.write()
        problems = verify_folder(folder, release, channel) if folder.is_dir() else [f"no {channel} release {release}"]
        from .util import write_json_atomic

        write_json_atomic(
            receipt.folder / "verify.json",
            {
                "channel": channel,
                "release_id": release,
                "problems": problems,
                "schema_version": 1,
                "status": "FAIL" if problems else "PASS",
            },
        )
        if channel == "private":
            receipt["data_release_id"] = release
        if problems:
            for line in problems[:20]:
                print(f"verify: {line}", file=sys.stderr)
            return receipt.finish("FAILED", EXIT_INTEGRITY, "RELEASE_VERIFY_FAILED")
        print(f"verify: {channel} release {release} is intact")
        return receipt.finish("COMPLETED", 0)
    except Exception as error:  # noqa: BLE001 - every failure closes its receipt
        raise internal_failure(receipt, error) from error
    finally:
        catalog.close()
        lock.release()


def dispatch(args: argparse.Namespace) -> int:
    if args.command == "run":
        from .pipeline import run_command

        return run_command(args.workspace, args.profile, args.input_manifest)
    if args.command == "publish":
        from .public import publish_command

        return publish_command(args.workspace, args.candidate, args.approval)
    if args.command == "rollback":
        from .public import rollback_command

        return rollback_command(args.workspace, args.channel, args.release, args.approval)
    if args.command == "verify":
        return verify_command(args.workspace, args.release, args.channel)
    if args.command == "dashboard":
        from .dashboard import launch

        return launch(args.workspace, args.port)
    if args.command == "analysis":
        from .analysis import analysis_command
        from .research.commands import run_session

        return run_session(args.workspace, "analysis", lambda s: analysis_command(s, args.protocol, args.release))
    if args.command == "cycle":
        from .cycle import cycle_command

        return cycle_command(args.workspace, args.protocol_id)
    if args.command == "health":
        from .health import health_command

        return health_command(args.workspace, args.protocol_id, args.json)
    if args.command == "backup":
        from .backup import backup_command

        return backup_command(args.workspace, args.to)
    if args.command == "restore":
        from .backup import restore_command

        return restore_command(args.source, args.workspace)
    if args.command == "research":
        from .research import commands

        return commands.dispatch(args)
    raise CommandError(2, None, f"unknown command {args.command}")


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        code = dispatch(args)
    except CommandError as error:
        if error.message:
            print(f"wake-inspections: {error.message}", file=sys.stderr)
        code = error.exit_code
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)


if __name__ == "__main__":
    main()
