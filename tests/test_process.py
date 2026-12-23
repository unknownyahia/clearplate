"""The problem loop and the decision log keep their promises (docs/PRINCIPLES.md).

A closed problem must name a guard that exists, so the same mistake cannot pass silently twice. A decision must
keep its alternatives, the reason each was not chosen, and the evidence that would reopen it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from conftest import ROOT, anchors

PROBLEMS = ROOT / "docs" / "problems"
DECISIONS = ROOT / "docs" / "decisions"


def fields(text: str) -> dict[str, str]:
    table = {}
    for line in text.splitlines():
        match = re.match(r"^\| ([^|]+?) \| (.+) \|$", line)
        if match and match.group(1) not in ("Field", "---"):
            table[match.group(1)] = match.group(2)
    return table


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {name.strip(): body.strip() for name, body in zip(parts[1::2], parts[2::2], strict=True)}


def guard_exists(reference: str) -> bool:
    """`tests/file.py::test_name`, `path#anchor` or a path in the repository."""
    if "::" in reference:
        file, name = reference.split("::")
        path = ROOT / file
        return path.is_file() and re.search(rf"^def {re.escape(name)}\(", path.read_text(), flags=re.M) is not None
    path, _, anchor = reference.partition("#")
    target = ROOT / path
    if not target.exists():
        return False
    return not anchor or anchor in anchors(target)


def problem_files() -> list[Path]:
    return sorted(PROBLEMS.glob("P-*.md"))


def decision_files() -> list[Path]:
    return sorted(DECISIONS.glob("D-*.md"))


@pytest.mark.parametrize("path", problem_files(), ids=lambda p: p.stem[:5])
def test_every_problem_goes_through_the_loop(path: Path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith(f"# {path.stem[:5]}: ")
    table, body = fields(text), sections(text)
    assert {"Identify", "Diagnose", "Design", "Push through", "Never again"} <= set(body)
    assert all(body[name] for name in ("Identify", "Diagnose", "Design"))
    assert "Root cause" in body["Diagnose"] or table["Status"].startswith("Open")
    status = table["Status"]
    assert status.startswith(("Open", "Closed"))
    assert table.get("Part") and table.get("Found")
    if status.startswith("Closed"):
        guards = re.findall(r"`([^`]+)`", table.get("Guard", ""))
        assert guards, "a closed problem names its guard"
        missing = [guard for guard in guards if not guard_exists(guard)]
        assert missing == [], f"{path.name}: guards that do not exist: {missing}"
    else:
        assert table.get("Plan") and table.get("Due"), "an open problem has a plan and a due date"


@pytest.mark.parametrize("path", decision_files(), ids=lambda p: p.stem[:5])
def test_every_decision_keeps_its_why_and_why_not(path: Path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith(f"# {path.stem[:5]}: ")
    table, body = fields(text), sections(text)
    status = table["Status"]
    assert status.startswith(("Accepted", "Proposed", "Superseded by D-", "Retired"))
    if status.startswith("Superseded by D-"):
        successor = re.match(r"Superseded by (D-\d{3})", status).group(1)
        assert list(DECISIONS.glob(f"{successor}-*.md")), f"{successor} does not exist"
    assert table.get("Decided") and table.get("Revisit when") and table.get("Part")
    assert {"Context", "Decision", "Alternatives", "Consequences", "History"} <= set(body)
    options = re.split(r"^### ", body["Alternatives"], flags=re.M)[1:]
    assert options, "a decision lists at least one alternative"
    assert all("Why not:" in option for option in options), "every alternative says why it was not chosen"
    assert re.search(r"^- ", body["History"], flags=re.M), "a decision keeps its history"


@pytest.mark.parametrize("folder,prefix", [(PROBLEMS, "P"), (DECISIONS, "D")])
def test_logs_are_numbered_and_indexed(folder: Path, prefix: str):
    files = sorted(folder.glob(f"{prefix}-*.md"))
    numbers = [int(path.stem[2:5]) for path in files]
    assert numbers == list(range(1, len(files) + 1)), "numbers run without gaps and are never reused"
    index = (folder / "README.md").read_text(encoding="utf-8")
    for path in files:
        row = next((line for line in index.splitlines() if f"({path.name})" in line), None)
        assert row, f"{path.name} is missing from the index"
        status = re.split(r"[,;]", fields(path.read_text(encoding="utf-8"))["Status"])[0]  # qualifiers stay in the file
        assert row.rstrip(" |").rsplit("|", 1)[1].strip() == status, f"the index shows another status for {path.name}"
