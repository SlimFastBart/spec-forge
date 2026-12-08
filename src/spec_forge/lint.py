"""Spec lint: the checks a task spec must pass before it is approved or started (DECISIONS 058).

Port of Test-SpecLint and Format-SpecLint (core/dispatch_lib.ps1). A hard hit refuses the approve and the job start;
a soft hit only warns. Line numbers are 1-based.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable
from dataclasses import dataclass

_FENCE_OPEN = re.compile(r"^\s*(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")
_HEADING = re.compile(r"^##\s+(.+)$")
_SKILLS = re.compile(r"^Skills:\s*(.*)$", re.IGNORECASE)
_REVIEW = re.compile(r"(?i)\bReview:\s*(\S*)")
_MODEL = re.compile(r"(?i)\bModel:\s*(\S*)")
_TURNS = re.compile(r"(?i)\bTurns:\s*(\S*)")
_PROFILE = re.compile(r"(?i)\bProfile:\s*(\w+)")
_CRITERIA_OPEN = re.compile(r"(?i)^Acceptance criteria")
_CHECK_OPEN = re.compile(r"(?i)^Check in game")
_NUMBERED = re.compile(r"^(\d{3})-")
_GAME_PROFILES = ("map", "ui", "gameplay", "full")
_OPEN_IN_CRITERIA = (
    ("TBD", r"\bTBD\b"),
    ("???", r"\?\?\?"),
    ("owner decides", r"(?i)owner decides"),
)


@dataclass(frozen=True)
class LintHit:
    hard: bool
    line: int
    msg: str


def spec_lint(
    text: str,
    file: str = "",
    others: Iterable[str] = (),
    skills: Iterable[str] | None = None,
) -> list[LintHit]:
    """Every problem in the spec. file is its name (NNN-slug.md, '' skips the number check), others are the other
    names in the tasks folder, skills the known skill folders (None skips the Skills check)."""
    hits: list[LintHit] = []
    lines = re.split(r"\r?\n", text)
    head = lines[:10]
    if skills is not None:
        known = set(skills)
        for index, line in enumerate(head):
            match = _SKILLS.match(line)
            if match is None:
                continue
            for name in (part.strip() for part in match.group(1).split(",")):
                if name and name not in known:
                    hits.append(LintHit(False, index + 1, f"skill '{name}' has no folder in the skills source"))
    for index, line in enumerate(head):
        match = _REVIEW.search(line)
        if match is not None and match.group(1).lower() not in ("yes", "no"):
            hits.append(LintHit(False, index + 1, f"Review '{match.group(1)}' is not yes or no"))
    header = next((i for i, line in enumerate(lines[:8]) if re.match(r"^Status:", line, re.IGNORECASE)), -1)
    profile = ""
    if header < 0:
        hits.append(LintHit(True, 1, "no header line (Status: Depends on: Model: Profile:) in the first 8 lines"))
    else:
        line = lines[header]
        number = header + 1
        for key in ("Depends on", "Model", "Profile"):
            if not re.search(rf"\b{key}:", line, re.IGNORECASE):
                hits.append(LintHit(True, number, f"header has no {key}:"))
        model = _MODEL.search(line)
        if model is not None and model.group(1).lower() not in ("haiku", "sonnet", "opus"):
            hits.append(LintHit(True, number, f"Model '{model.group(1)}' is not haiku, sonnet or opus"))
        turns = _TURNS.search(line)
        if turns is not None and not _turns_ok(turns.group(1)):
            hits.append(LintHit(True, number, f"Turns '{turns.group(1)}' is not a number in 20..150"))
        found = _PROFILE.search(line)
        if found is not None:
            profile = found.group(1).lower()
    fence = ""
    fence_line = 0
    criteria = False
    in_criteria = False
    check = False
    for index, line in enumerate(lines):
        if fence:
            close = _FENCE_CLOSE.match(line)
            if close is not None and close.group(1)[0] == fence[0] and len(close.group(1)) >= len(fence):
                fence = ""
            continue
        opened = _FENCE_OPEN.match(line)
        if opened is not None:
            fence = opened.group(1)
            fence_line = index + 1
            continue
        heading = _HEADING.match(line)
        if heading is not None:
            title = heading.group(1)
            in_criteria = _CRITERIA_OPEN.match(title) is not None
            if in_criteria:
                criteria = True
            if _CHECK_OPEN.match(title) is not None:
                check = True
            continue
        if in_criteria:
            for name, pattern in _OPEN_IN_CRITERIA:
                if re.search(pattern, line):
                    hits.append(LintHit(False, index + 1, f"criterion is not testable: {name}"))
    if fence:
        hits.append(LintHit(True, fence_line, "code fence opened here is never closed"))
    if not criteria:
        hits.append(LintHit(True, 1, "no ## Acceptance criteria section"))
    if profile in _GAME_PROFILES and not check:
        hits.append(LintHit(False, 1, f"game task (Profile {profile}) has no ## Check in game section"))
    number_match = _NUMBERED.match(file)
    if number_match is not None:
        prefix = number_match.group(1)
        for other in others:
            if other != file and fnmatch.fnmatch(other.lower(), f"{prefix}-*.md"):
                hits.append(LintHit(True, 1, f"number {prefix} is also used by {other}"))
    return hits


def _turns_ok(value: str) -> bool:
    try:
        return 20 <= int(value) <= 150
    except ValueError:
        return False


def format_spec_lint(hits: Iterable[LintHit]) -> str:
    """One line for the refusal: 'spec lint: line N: msg; line M: msg'."""
    return "spec lint: " + "; ".join(f"line {hit.line}: {hit.msg}" for hit in hits)
