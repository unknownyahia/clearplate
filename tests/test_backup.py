"""Backup and restore with five ordered checks (CONTRACTS section 15)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from conftest import cli, receipts
from wake_inspections.backup import LEFT_OUT
from wake_inspections.live import source_contract
from wake_inspections.workspace import Workspace

CHECK_ORDER = ["files_present", "digests", "pinned_payloads", "releases_verify", "replay"]
CONTRACTS = Path(__file__).resolve().parents[1] / "docs" / "implementation" / "CONTRACTS.md"


def layout_parts() -> list[str]:
    """The parts of the workspace layout in CONTRACTS section 2, one level deep: private/raw, public/status.json."""
    text = CONTRACTS.read_text(encoding="utf-8")
    block = text.split("## 2. Workspace layout", 1)[1].split("```text", 1)[1].split("```", 1)[0]
    parts, top = [], ""
    for line in block.splitlines():
        if not line.strip():
            continue
        if not line.startswith(" "):
            top = line.split()[0].rstrip("/")
            continue
        part = f"{top}/{line.split()[0].split('/')[0]}"
        if part not in parts:
            parts.append(part)
    return parts


def restore_report(workspace: Path) -> dict:
    found = list((workspace / "private" / "receipts").glob("*/restore.json"))
    assert len(found) == 1
    return json.loads(found[0].read_text())


def test_backup_and_restore_round_trip(demo_copy: Path, tmp_path: Path):
    # the Step 5 decisions and the cycle's record of its runs come back with the rest (P-018)
    (demo_copy / "private" / "source_contract.json").write_text(
        json.dumps({"key_modes": {"inspections": "natural_key"}})
    )
    cycle_log = '{"exit": 0, "finished": true}\n'
    (demo_copy / "private" / "cycle_runs.jsonl").write_text(cycle_log)
    backup = tmp_path / "backup"
    assert cli("backup", "--workspace", demo_copy, "--to", backup).returncode == 0
    listing = json.loads((backup / "backup_manifest.json").read_text())
    assert any(path.startswith("private/raw/") for path in listing["files"])
    assert (
        listing["private_pointer"]
        == json.loads((demo_copy / "private" / "current.json").read_text())["data_release_id"]
    )
    restored = tmp_path / "restored"
    result = cli("restore", "--from", backup, "--workspace", restored)
    assert result.returncode == 0, result.stdout + result.stderr
    report = restore_report(restored)
    assert [c["name"] for c in report["checks"]] == CHECK_ORDER
    assert all(c["status"] == "PASS" for c in report["checks"])
    run = [r for r in receipts(restored) if r["command"] == "restore"][-1]
    assert run["status"] == "COMPLETED" and run["run_seq"] > 1
    assert source_contract(Workspace(restored))["key_modes"]["inspections"] == "natural_key"
    assert (restored / "private" / "cycle_runs.jsonl").read_text() == cycle_log
    # the restored workspace keeps working: the same inputs are NO_CHANGE there
    demo = Path(__file__).resolve().parent / "fixtures" / "demo" / "input_manifest.json"
    assert cli("run", "--profile", "fixture", "--input-manifest", demo, "--workspace", restored).returncode == 0
    assert receipts(restored)[-1]["status"] == "NO_CHANGE"


def test_restore_refusals(demo_copy: Path, tmp_path: Path):
    backup = tmp_path / "backup"
    assert cli("backup", "--workspace", demo_copy, "--to", backup).returncode == 0
    listing = json.loads((backup / "backup_manifest.json").read_text())

    corrupted = tmp_path / "corrupted"
    shutil.copytree(backup, corrupted)
    first = sorted(listing["files"])[0]
    with open(corrupted / first, "ab") as stream:
        stream.write(b"x")
    target = tmp_path / "t1"
    assert cli("restore", "--from", corrupted, "--workspace", target).returncode == 4
    report = restore_report(target)
    assert [c["status"] for c in report["checks"]] == ["PASS", "FAIL", "SKIPPED", "SKIPPED", "SKIPPED"]

    unpinned = tmp_path / "unpinned"
    shutil.copytree(backup, unpinned)
    raw = sorted(p for p in listing["files"] if p.startswith("private/raw/"))[0]
    (unpinned / raw).unlink()
    trimmed = json.loads((unpinned / "backup_manifest.json").read_text())
    del trimmed["files"][raw]
    (unpinned / "backup_manifest.json").write_text(json.dumps(trimmed))
    target = tmp_path / "t2"
    assert cli("restore", "--from", unpinned, "--workspace", target).returncode == 4
    assert [r for r in receipts(target) if r["command"] == "restore"][-1][
        "reason_code"
    ] == "RESTORE_MISSING_PINNED_PAYLOAD"

    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "keep.txt").write_text("keep")
    assert cli("restore", "--from", backup, "--workspace", occupied).returncode == 2
    assert cli("backup", "--workspace", demo_copy, "--to", backup).returncode == 2  # target not empty


def test_every_part_of_the_layout_is_backed_up_or_left_out_on_purpose(demo_copy: Path, tmp_path: Path):
    """P-018: a part added to the workspace layout must be copied by backup, or named in backup.LEFT_OUT with why."""
    parts = layout_parts()
    assert {"private/source_contract.json", "private/cycle_runs.jsonl", "public/status.json"} <= set(parts)
    assert set(LEFT_OUT) <= set(parts), "LEFT_OUT names a part that is not in the layout"
    for part in parts:  # give every part something to copy
        path = demo_copy / part
        if path.exists():
            continue
        if path.suffix:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}\n")
        else:
            path.mkdir(parents=True)
            (path / "kept.txt").write_text("kept\n")
    backup = tmp_path / "backup"
    assert cli("backup", "--workspace", demo_copy, "--to", backup).returncode == 0
    listing = json.loads((backup / "backup_manifest.json").read_text())
    copied = {"/".join(Path(name).parts[:2]) for name in listing["files"]}
    for part in parts:
        if part in LEFT_OUT:
            assert part not in copied, f"{part} is copied, but LEFT_OUT says it is left out"
        else:
            assert part in copied, (
                f"{part} is in the workspace layout, but backup neither copies it nor names it in LEFT_OUT"
            )
