"""The verifier step after a job: settings, brief, arguments, verdict rule and report section (DECISIONS 071).

Port of the pure parts of core/review_lib.ps1 from Read-VerifierSettings to Set-VerifierSection. Reading and writing
the verifier's file block (Read-FileBlocks, Write-FileBlocks, Format-FileBlockHelp) and the owner's attachment lines
belong to other libraries; the caller passes them in as text.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from spec_forge.file_blocks import FileBlock, FileMarkers, block_path, read_file_blocks, write_file_blocks

_REPORT_TAIL = re.compile(r"(?m)^(Stats:|<!-- usage -->)")
_VERIFIER_SECTION = re.compile(r"(?ms)^## Verifier\r?\n.*?(?=^## |^Stats:|^<!-- usage -->|\Z)")
_MUST_CHECK = re.compile(r"(?im)^\s*must-check:\s*(.+)$")
_UNAVAILABLE = re.compile(r"(?im)^\s*Verifier:\s*unavailable")
_PROOF_LINE = re.compile(r"(?im)^\s*[-*]\s*C(\d+)\s*\(([^)]*)\)\s*:\s*Proof:\s*(data|visual|user|not checked)\b")
_PNG = re.compile(r"[\w./\\-]+\.png")


@dataclass(frozen=True)
class VerifierSettings:
    enabled: bool = False
    model: str = ""
    turns: int = 40
    max_shots: int = 8
    skill: str = "verify"
    tool: str = ""
    command: str = ""
    stop_args: tuple[str, ...] = ()
    report: str = "Docs/Reports/verify-{id}.md"
    plan: str = ""


@dataclass
class VerifierOutcome:
    verdict: str
    note: str
    soft: bool
    failed: list[str]
    evidence: bool = False


def read_verifier_settings(path: Path, reports_rel: str) -> VerifierSettings:
    """The 'verifier' object of the session file; none (or no file, or broken JSON) means disabled."""
    defaults = VerifierSettings(report=f"{reports_rel}/verify-{{id}}.md")
    if not path.exists():
        return defaults
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return defaults
    verifier = data.get("verifier") if isinstance(data, dict) else None
    if not isinstance(verifier, dict):
        return defaults
    values: dict[str, Any] = {"enabled": True, "report": defaults.report}
    for key in ("model", "tool", "command", "report", "plan"):
        if verifier.get(key):
            values[key] = str(verifier[key])
    if isinstance(verifier.get("skill"), str):  # an empty text is allowed: no skill to load (DECISIONS 136)
        values["skill"] = verifier["skill"]
    if verifier.get("turns"):
        values["turns"] = int(verifier["turns"])
    if verifier.get("maxShots"):
        values["max_shots"] = int(verifier["maxShots"])
    if verifier.get("stopArgs"):
        values["stop_args"] = tuple(str(item) for item in verifier["stopArgs"])
    return VerifierSettings(**values)


def verifier_path(pattern: str, num: str) -> str:
    return pattern.replace("{id}", num)


def verifier_model(builder: str, setting: str = "") -> str:
    """The settings value wins, else the builder's model (the task's), else sonnet."""
    return setting or builder or "sonnet"


def verifier_args(num: str, settings: VerifierSettings, session_args: Sequence[str] = ()) -> list[str]:
    """Read tools, the Skill tool and Bash only in the one configured command form (no write tool)."""
    allow = f"Read,Grep,Glob,Skill,Bash({settings.command}:*)"
    return [
        "--allowedTools",
        allow,
        "--disallowedTools",
        "WebFetch,WebSearch",
        "--max-turns",
        str(settings.turns),
        *session_args,
    ]


def _skill_clause(skill: str) -> str:
    return f"load the {skill} skill and follow it: " if skill.strip() else ""


def _skill_sentence(skill: str) -> str:
    return f"Load the {skill} skill and follow it. " if skill.strip() else ""


def verifier_prompt(num: str, settings: VerifierSettings, reports_rel: str) -> str:
    return (
        f"You are the verifier of task {num} in this repo's automated workflow; you did not build it. Read "
        f"{reports_rel}/verify-brief-{num}.md first, {_skill_clause(settings.skill)}drive the running "
        "program as a user would, look at screenshots, and return the evidence report "
        f"{verifier_path(settings.report, num)} as a file block in your final reply (you have no Write tool). "
        "Nobody is watching: do not ask questions."
    )


def verifier_brief(
    num: str,
    spec_text: str,
    plan_text: str,
    pngs: Sequence[str],
    settings: VerifierSettings,
    block_help: str,
    builder_report: str = "",
    attachment_lines: str = "",
) -> str:
    """Rules line, scenario PNGs (at most max_shots), the owner's pictures, the test plan, the spec and, when the
    job did not pass, the builder's report."""
    shots = [png for png in pngs if png][: settings.max_shots]
    report = verifier_path(settings.report, num)
    out = (
        f"# Verifier brief for task {num}\n\n{_skill_sentence(settings.skill)}Program control: only "
        f"`{settings.command} ...`. You have no Write tool: return the report {report} as one block in your final "
        f"reply: {block_help}, each marker on its own line; the watcher writes it. Read at most {settings.max_shots} "
        "screenshots in total. Stop the program at the end.\n\n"
    )
    out += "## Scenario run PNGs\n" + ("\n".join(f"- PNG: {png}" for png in shots) if shots else "(none)") + "\n\n"
    if attachment_lines:
        out += (
            "## Attached pictures (the owner's, with what to look at; read each with the Read tool, they do not "
            f"count against the screenshot limit)\n{attachment_lines}\n\n"
        )
    plan = plan_text.strip() or "(none: every criterion about something on screen counts as must-check)"
    out += f"## Test plan\n{plan}\n\n## Spec\n{spec_text.strip()}\n"
    if builder_report:
        out += (
            "\n## Builder report (the job did not pass; your report is evidence of what the program shows, it does "
            f"not change the verdict)\n{builder_report.strip()}\n"
        )
    return out


def verifier_must_check(plan_text: str) -> list[str]:
    """The criterion numbers a test plan marks must-check (a line 'must-check: 1, 3')."""
    match = _MUST_CHECK.search(plan_text)
    return re.findall(r"\d+", match.group(1)) if match else []


def verifier_outcome(verdict: str, text: str, must_check: Sequence[str] = ()) -> VerifierOutcome:
    """A visible criterion without visual or user proof, or 'not checked' on a must-check one, turns GREEN into RED.
    An unavailable verifier or no report is soft: the verdict stays and the note says so."""
    if not text or _UNAVAILABLE.search(text):
        return VerifierOutcome(verdict, "verifier unavailable", True, [])
    failed: list[str] = []
    for match in _PROOF_LINE.finditer(text):
        number, tags, proof = match.group(1), match.group(2), match.group(3).lower()
        must = re.search(r"(?i)\bmust\b", tags) is not None or number in must_check
        visible = re.search(r"(?i)\bvisible\b", tags) is not None
        if (visible and proof not in ("visual", "user")) or (must and proof == "not checked"):
            failed.append(f"C{number}")
    if failed:
        return VerifierOutcome(
            "RED" if verdict == "GREEN" else verdict, f"verifier: {failed[0]} not proven", False, failed
        )
    return VerifierOutcome(verdict, "verifier: proven", False, [])


def verifier_mode(verdict: str, build_ok: bool) -> str:
    """gate (GREEN or NEEDS-EYES), evidence (RED or NEEDS-ATTENTION with a passing build) or skip."""
    if verdict in ("GREEN", "NEEDS-EYES"):
        return "gate"
    if verdict in ("RED", "NEEDS-ATTENTION") and build_ok:
        return "evidence"
    return "skip"


def build_passed(verify_text: str) -> bool:
    return re.search(r"(?m)^BUILD:\s*PASS\b", verify_text) is not None


def verifier_mode_outcome(mode: str, verdict: str, text: str, must_check: Sequence[str] = ()) -> VerifierOutcome:
    """The outcome per mode: evidence keeps the verdict as it was; gate is unchanged."""
    outcome = verifier_outcome(verdict, text, must_check)
    outcome.evidence = mode == "evidence"
    if outcome.evidence:
        outcome.verdict = verdict
    return outcome


def set_verifier_section(report_text: str, outcome: VerifierOutcome, note: str, rel: str, verifier_text: str) -> str:
    """The report with its '## Verifier' section (replaced, before the Stats footer). Evidence mode lists the PNGs
    the verifier's report names."""
    text = _VERIFIER_SECTION.sub("", report_text)
    if not outcome.evidence:
        line = f"{note} ({rel})"
    elif outcome.soft:
        line = f"Verifier: unavailable ({rel})"
    else:
        line = f"Evidence only (verdict unchanged): {note} ({rel})"
    section = f"## Verifier\n{line}\n"
    if outcome.evidence:
        pngs = list(dict.fromkeys(_PNG.findall(verifier_text)))
        if pngs:
            section += "Screenshots:\n" + "\n".join(f"- {png}" for png in pngs) + "\n"
    section += "\n"
    tail = _REPORT_TAIL.search(text)
    if tail:
        return text[: tail.start()] + section + text[tail.start() :]
    return text.rstrip() + "\n\n" + section


def save_verifier_report(root: Path, num: str, settings: VerifierSettings, markers: FileMarkers, reply: str) -> str:
    """Write the verifier's report from its reply: the first non-empty block whose path is the settings report path.
    Without one, write 'Verifier: unavailable (no report block in the reply)' (soft in verifier_outcome). Returns
    the text written."""
    wanted = verifier_path(settings.report, num)
    blocks = read_file_blocks(reply, markers).files
    chosen = next((b for b in blocks if block_path(b.path, str(root)) == wanted and b.content.strip()), None)
    block = chosen or FileBlock(wanted, "Verifier: unavailable (no report block in the reply)\n")
    write_file_blocks(root, [block])
    return block.content.replace("\r\n", "\n")
