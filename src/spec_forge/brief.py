"""Brief slice 1: turn budget per profile, model and spec header.

Port of Get-MaxTurns, Get-SpecTurns and Get-JobMaxTurns in core/brief_lib.ps1. The profile names are
generic here (quick, standard, long, full) with the same numbers; the game's names (ui, gameplay, ...)
stay out of this package (DECISIONS 031). Header lines are the first six lines of the spec.
"""

from __future__ import annotations

import re

_BUDGET = {"quick": 45, "standard": 70, "long": 90, "full": 120}
_HEADER_LINES = 6
_TURNS_MIN = 20
_TURNS_MAX = 150
_TURNS = re.compile(r"\bTurns:\s*(\S+)", re.IGNORECASE)
_PROFILE = re.compile(r"\bProfile:\s*(\S+)", re.IGNORECASE)


def _header(spec_text: str) -> str:
    return "\n".join(spec_text.splitlines()[:_HEADER_LINES])


def spec_turns(spec_text: str) -> int:
    """The Turns value from the spec header, 0 when missing or outside 20 to 150."""
    match = _TURNS.search(_header(spec_text))
    if match is None:
        return 0
    try:
        value = int(match.group(1))
    except ValueError:
        return 0
    return value if _TURNS_MIN <= value <= _TURNS_MAX else 0


def spec_profile(spec_text: str) -> str:
    """The Profile value from the spec header; quick when missing or unknown."""
    match = _PROFILE.search(_header(spec_text))
    if match is None:
        return "quick"
    name = match.group(1).lower()
    return name if name in _BUDGET else "quick"


def max_turns(profile: str, model: str, spec_turns: int = 0) -> int:
    """Turn budget for a job: the spec's Turns if in range, else the profile's; haiku gets 60 percent."""
    turns = _BUDGET.get(profile, _BUDGET["quick"])
    if _TURNS_MIN <= spec_turns <= _TURNS_MAX:
        turns = spec_turns
    if model == "haiku":
        turns = int(turns * 0.6)
    return turns


def job_max_turns(spec_text: str, model: str) -> int:
    """Turn budget for a job from its spec text; no spec means the quick profile."""
    if not spec_text:
        return max_turns("quick", model)
    return max_turns(spec_profile(spec_text), model, spec_turns(spec_text))


def build_brief(
    job: str,
    spec_name: str,
    spec_text: str,
    turn_budget: int,
    report_dir: str = "Docs/Reports",
    verify_command: str = "",
) -> str:
    """The prompt of the builder session (English since DECISIONS 137, so the report is in the spec's language
    family, not the owner's). With a verify command the brief names the one command the session may run to test."""
    lines = [
        f"Task {job} ({spec_name}). Carry out the specification below.",
        f"Turn limit: {turn_budget}. Change only the files the specification requires.",
        f"At the end write the report to {report_dir}/{job}.md: status (GREEN, NEEDS-EYES or RED), changed files, "
        "the test result and what is left to do.",
        "Report format: the first line is the status line `Status: GREEN` (or NEEDS-EYES, RED); then a table with one "
        "row per acceptance criterion of the specification, as `| N | criterion | test |` (N is the criterion "
        "number, test is the name of the test that checks it; without a test, say what evidence confirmed it).",
    ]
    if verify_command.strip():
        lines.append(
            f"Run the tests with exactly: `{verify_command.strip()}`. Other shell commands are refused in this "
            "session; if the tests cannot run, say so in the report and use NEEDS-EYES."
        )
    lines += ["", "--- SPECIFICATION ---", spec_text.rstrip()]
    return "\n".join(lines) + "\n"
