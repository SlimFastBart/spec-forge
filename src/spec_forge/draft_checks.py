"""Checks on a draft before it is approved automatically (DECISIONS 050).

Port of Get-DraftFront, Get-DraftPathRefs, Get-DraftPathProblems, Get-DraftSpecFileCount, Get-TextFiles and
Test-AutoApproveSmall (core/dispatch_lib.ps1, core/agent.ps1). The extension list is generic. The screen-name check
(Get-KnownScreens) is the game's and stays in its adapter.
"""

from __future__ import annotations

import re
from pathlib import Path

from spec_forge.drafts import draft_flow, draft_questions, draft_spec

SMALL_CARD_MAX_FILES = 3
SMALL_CARD_KINDS = ("fix", "art", "docs")
_TEXT_FILE = re.compile(
    r"[\w.-]+(?:[/\\][\w.-]+)*\.(?:cs|ps1|json|md|js|ts|py|html|png|txt|toml|yml|yaml|sh|bat)\b", re.IGNORECASE
)
_PATH_REF = re.compile(r"(?<![\w/.\\-])((?:[\w.-]+/)+[\w.-]*\w\.[A-Za-z0-9]+)(?::(\d+)(?:-(\d+))?)?")
_NEW_OR_CREATE = re.compile(r"\b(new|create[sd]?)\b", re.IGNORECASE)
_WHERE = r"(?ms)^##\s+{name}[ \t]*\r?$(.*?)(?=^##\s|^`{{3,}}|\Z)"
_BLOCKER_LINE = re.compile(r"(?mi)^\s*\d+\.\s*\**\s*Blocker:")


def draft_front(text: str, key: str) -> str:
    """A value from the draft's front matter, or '' when there is none."""
    match = re.match(r"\A---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if match is None:
        return ""
    found = re.search(rf"(?m)^{re.escape(key)}:[ \t]*(.*?)[ \t]*\r?$", match.group(1))
    return found.group(1) if found else ""


def draft_path_refs(text: str) -> list[tuple[str, int]]:
    """Paths named in the 'Where in the code' section with their line (the last number of a range; 0 when none).
    A line that says new or create is not an existing file, so it is skipped."""
    refs: list[tuple[str, int]] = []
    for section in re.finditer(_WHERE.format(name="Where in the code"), text):
        for line in section.group(1).splitlines():
            if _NEW_OR_CREATE.search(line):
                continue
            for match in _PATH_REF.finditer(line):
                if match.group(3):
                    number = int(match.group(3))
                elif match.group(2):
                    number = int(match.group(2))
                else:
                    number = 0
                refs.append((match.group(1), number))
    return refs


def draft_path_problems(root: Path, text: str) -> list[str]:
    """Paths that do not exist, and lines past the end of an existing file. Each path and line is checked once."""
    problems: list[str] = []
    seen: set[str] = set()
    line_counts: dict[Path, int] = {}
    for path, number in draft_path_refs(text):
        key = f"{path}:{number}"
        if key in seen:
            continue
        seen.add(key)
        target = root / path
        if not target.is_file():
            problems.append(f"{path}: no such file")
            continue
        if number <= 0:
            continue
        if target not in line_counts:
            line_counts[target] = len(target.read_bytes().decode("utf-8", errors="replace").splitlines())
        if number > line_counts[target]:
            problems.append(f"{path}:{number}: past the end ({line_counts[target]} lines)")
    return problems


def text_files(text: str) -> list[str]:
    """Distinct file names in the text, lower case, in order of first appearance."""
    names: list[str] = []
    for match in _TEXT_FILE.finditer(text):
        name = match.group(0).replace("\\", "/").lower()
        if name not in names:
            names.append(name)
    return names


def draft_spec_file_count(text: str) -> int:
    """How many files the spec names in Scope, or in Where in the code when Scope names none."""
    spec = draft_spec(text)
    for name in ("Scope", "Where in the code"):
        sections = "\n".join(match.group(1) for match in re.finditer(_WHERE.format(name=name), spec))
        count = len(text_files(sections))
        if count:
            return count
    return 0


def small_card_ok(kind: str, draft: str) -> bool:
    """A small, simple, ready draft that may be approved without the owner: fix, art or docs, complexity simple,
    no path problems, no blocker question, and one to three files."""
    if draft_flow(draft) != "ready" or draft_front(draft, "complexity") != "simple":
        return False
    if kind not in SMALL_CARD_KINDS or draft_front(draft, "check_paths"):
        return False
    if any(re.search(r"\bblocker\b", question.q, re.IGNORECASE) for question in draft_questions(draft)):
        return False
    if _BLOCKER_LINE.search(draft):
        return False
    return 1 <= draft_spec_file_count(draft) <= SMALL_CARD_MAX_FILES
