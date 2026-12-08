"""Verdict rules: how a finished job becomes GREEN, NEEDS-EYES or RED.

Port of Get-TaskVerdict (core/verdict_lib.ps1) and Get-ReportTextVerdict and Get-JobRedOf
(core/merge_lib.ps1). Only the first ten lines of a report count, so text further down cannot change
the verdict. The Verdict pattern is case-sensitive, as [regex]::Match was in PowerShell.
"""

from __future__ import annotations

import re

_VERDICT_LINE = re.compile(r"(?m)^Verdict:\s*(GREEN|NEEDS-EYES|NEEDS-ATTENTION|RED)\b")
_HEADER_LINES = 10


def get_task_verdict(all_machine_pass: bool, has_eyes_items: bool) -> str:
    """GREEN needs both: every machine check passed and no item for a human to look at."""
    return "GREEN" if all_machine_pass and not has_eyes_items else "NEEDS-EYES"


def get_report_text_verdict(text: str | None) -> str | None:
    """The verdict on the Verdict: line in the first ten lines of a report, or None. NEEDS-ATTENTION counts as RED."""
    lines = (text or "").replace("\r", "").split("\n")[:_HEADER_LINES]
    match = _VERDICT_LINE.search("\n".join(lines))
    if match is None:
        return None
    value = match.group(1)
    return "RED" if value == "NEEDS-ATTENTION" else value


def get_job_red_of(code: int, over: bool, report_text: str | None) -> bool:
    """Is a job RED? A failed exit (not from the turn budget) is RED; so is a missing report or a RED one."""
    if code != 0 and not over:
        return True
    if not report_text:
        return True
    return get_report_text_verdict(report_text) == "RED"
