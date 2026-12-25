"""The documentation matches the code it describes, so a reader can run what it says (docs/problems/)."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

from conftest import ROOT, anchors
from wake_inspections.cli import build_parser

RUNNABLE = ("bash", "sh", "zsh", "shell", "console")
PLACEHOLDER = re.compile(r"<[a-z_]+>|Your Name|your GitHub email", re.IGNORECASE)


def markdown_files() -> list[Path]:
    files = [ROOT / "README.md", ROOT / "PROJECT_PLAN.md", ROOT / "CHANGELOG.md"]
    files += sorted((ROOT / "docs").rglob("*.md"))
    return [path for path in files if path.is_file()]


def fenced_blocks(text: str) -> list[tuple[str, list[str]]]:
    blocks, language, lines = [], None, []
    for line in text.splitlines():
        if line.startswith("```"):
            if language is None:
                language, lines = line[3:].strip() or "plain", []
            else:
                blocks.append((language, lines))
                language = None
        elif language is not None:
            lines.append(line)
    return blocks


def test_command_blocks_run_as_written():
    """A command block holds no placeholder to fill in (docs/problems/P-006-placeholder-ran-literally.md)."""
    found = []
    for path in markdown_files():
        for language, lines in fenced_blocks(path.read_text(encoding="utf-8")):
            if language in RUNNABLE:
                found += [f"{path.relative_to(ROOT)}: {line.strip()}" for line in lines if PLACEHOLDER.search(line)]
    assert found == []


def test_relative_links_resolve():
    """Every link between the project's documents reaches an existing file and heading."""
    broken = []
    for path in markdown_files():
        text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
        for link in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", text)):
            if link.startswith(("http://", "https://", "mailto:")):
                continue
            target, _, anchor = link.partition("#")
            resolved = (path.parent / target).resolve() if target else path
            if not resolved.exists():
                broken.append(f"{path.relative_to(ROOT)}: {link}")
            elif anchor and resolved.suffix == ".md" and anchor not in anchors(resolved):
                broken.append(f"{path.relative_to(ROOT)}: {link} (no such heading)")
    assert broken == []


def test_readme_counts_match_the_repository():
    """The README's highlights quote counts that change with the work: tests, problems and decisions. Each one is
    counted again here, so a change that adds one cannot leave the README behind
    (docs/problems/P-024-the-readme-counts-went-stale.md)."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    line = next(line for line in readme if line.startswith("- **Engineering process.**"))
    quoted = {name: int(number) for number, name in re.findall(r"(\d+) (tests|problems|decisions)\b", line)}
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-o", "addopts="]
        + ["-m", "acceptance or not acceptance"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    total = re.search(r"^(\d+) tests? collected", collected.stdout, flags=re.M)
    assert total, (collected.stdout + collected.stderr)[-4000:]
    counted = {
        "tests": int(total.group(1)),
        "problems": len(list((ROOT / "docs" / "problems").glob("P-*.md"))),
        "decisions": len(list((ROOT / "docs" / "decisions").glob("D-*.md"))),
    }
    assert quoted == counted


def test_runtime_updates_rebuild_the_package():
    """Updating the scheduled job's runtime rebuilds the package (docs/problems/P-007-runtime-kept-old-code.md)."""
    lines = [line for line in (ROOT / "README.md").read_text().splitlines() if "UV_PROJECT_ENVIRONMENT=" in line]
    assert lines and all("--reinstall-package wake-inspections" in line for line in lines)


def commands() -> set[str]:
    parser = build_parser()
    top = next(action for action in parser._actions if action.dest == "command")  # noqa: SLF001
    names = set(top.choices) - {"research"}
    study = next(action for action in top.choices["research"]._actions if action.dest == "research_command")  # noqa: SLF001
    return names | {f"research {name}" for name in study.choices}


def test_every_command_is_documented():
    """Every CLI command appears in the README and in the architecture figure's command bar
    (docs/problems/P-010-figure-missed-a-command.md)."""
    readme = (ROOT / "README.md").read_text()
    table = readme[readme.index("## Commands") : readme.index("## Live capture")]
    figure = (ROOT / "docs" / "architecture" / "source" / "views.py").read_text()
    start = figure.index("wake-inspections ›")
    bar = figure[start : figure.index('color=C["teal7"])]', start)]
    missing = []
    for name in sorted(commands()):
        word = name.split()[-1]
        if not re.search(rf"\b{re.escape(word)}\b", table):
            missing.append(f"README commands table: {name}")
        if not re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", bar):
            missing.append(f"figure command bar: {name}")
    assert missing == []


def test_every_drawn_part_names_the_code_that_runs_it():
    """Each part of the architecture figure names, in views.BUILT_BY, code that exists, so the figure cannot show a
    part that was never built (docs/problems/P-019-the-figure-drew-parts-that-were-never-built.md)."""
    source = (ROOT / "docs" / "architecture" / "source" / "views.py").read_text()
    built_by = next(
        ast.literal_eval(node.value)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "BUILT_BY" for t in node.targets)
    )
    drawn = set(re.findall(r'\bmodule\(\s*"([a-z0-9-]+)"', source))
    assert len(drawn) >= 13 and drawn - set(built_by) == set(), "parts drawn without the code that runs them"
    problems = []
    for part, targets in built_by.items():
        if source.count(f'"{part}"') < 2:
            problems.append(f"{part}: BUILT_BY names a part that the figure does not draw")
        for target in targets:
            module, name = target.split(":")
            path = ROOT / "src" / Path(*module.split(".")).with_suffix(".py")
            tree = ast.parse(path.read_text()) if path.is_file() else ast.Module(body=[], type_ignores=[])
            defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
            if name not in defined:
                problems.append(f"{part}: {target} does not exist")
    assert problems == []


def contracts_section(number: int) -> str:
    text = (ROOT / "docs" / "implementation" / "CONTRACTS.md").read_text()
    start = text.index(f"\n## {number}. ")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_every_health_code_and_test_hook_is_documented():
    """Each health code the code can raise is in contracts section 19, and each WAKE_ variable it reads is in
    section 16: two more lists kept in two places (docs/problems/P-019-the-figure-drew-parts-that-were-never-built.md)."""
    source = "\n".join(path.read_text() for path in sorted((ROOT / "src").rglob("*.py")))
    codes = set(re.findall(r'Finding\(\s*"([A-Z0-9_]+)"', source))
    hooks = set(re.findall(r"\bWAKE_[A-Z_]+\b", source))
    assert len(codes) >= 14 and len(hooks) >= 5
    health, test_hooks = contracts_section(19), contracts_section(16)
    missing = [f"section 19: {code}" for code in sorted(codes) if f"`{code}`" not in health]
    missing += [f"section 16: {hook}" for hook in sorted(hooks) if f"`{hook}" not in test_hooks]
    assert missing == []
