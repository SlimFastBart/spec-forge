"""Branch words and the screenshots line in a spec's header (DECISIONS 060).

Port of Set-SpecBranchWords, Get-ItemBranch, Get-ItemImages, Get-ItemImagePaths and Add-ScreenshotsLine
(core/branch_lib.ps1, core/progress_lib.ps1, core/dispatch_lib.ps1). Pure text functions: the caller reads and writes
the spec and the tracker item.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

_IMAGE_NAME = re.compile(r"[a-z]\d{2,3}-\d{1,2}\.(png|jpg|webp|gif)", re.IGNORECASE)
_BRANCH_FIELD = re.compile(r"base:([A-Za-z0-9._/-]+)", re.IGNORECASE)
_BASE_WORD = re.compile(r"\s*\bBase:\s*[A-Za-z0-9._/-]+", re.IGNORECASE)
_TRIAL_WORD = re.compile(r"\s*\bTrial:\s*\S+", re.IGNORECASE)


def _status_index(lines: list[str]) -> int:
    return next((i for i, line in enumerate(lines[:8]) if re.match(r"Status:", line, re.IGNORECASE)), -1)


def set_branch_words(text: str, base: str, trial: bool) -> str:
    """Put the Base and Trial words on the Status line of the header: old ones are removed, then the new ones added."""
    lines = text.split("\n")
    index = _status_index(lines)
    if index < 0:
        return text
    carriage = lines[index].endswith("\r")
    header = lines[index].rstrip("\r")
    header = _TRIAL_WORD.sub("", _BASE_WORD.sub("", header))
    if base:
        header += f"   Base: {base}"
    if trial:
        header += "   Trial: yes"
    lines[index] = header + ("\r" if carriage else "")
    return "\n".join(lines)


def item_branch(field: str) -> tuple[str, bool]:
    """The tracker item's branch field as (base, trial): 'trial', 'base:<name>', or nothing."""
    if field.lower() == "trial":
        return ("", True)
    match = re.fullmatch(_BRANCH_FIELD.pattern, field, re.IGNORECASE)
    if match is not None:
        return (match.group(1), False)
    return ("", False)


def add_screenshots_line(text: str, paths: Iterable[str]) -> str:
    """A 'Screenshots:' line right under the Status line, unless there are no pictures or one is already there."""
    picked = [path for path in paths if path]
    lines = text.split("\n")
    if not picked or any(re.match(r"Screenshots:", line, re.IGNORECASE) for line in lines):
        return text
    index = _status_index(lines)
    if index < 0:
        return text
    lines.insert(index + 1, f"Screenshots: {', '.join(picked)}")
    return "\n".join(lines)


def item_image_paths(entry: Mapping[str, Any], tasks_rel: str) -> list[str]:
    """The item's pictures that are named after the item (<id>-N.png and so on), as paths under tasks_rel."""
    item_id = str(entry.get("id", ""))
    names: list[str] = []
    for raw in str(entry.get("images", "")).split(","):
        name = raw.strip()
        if _IMAGE_NAME.fullmatch(name) and name.startswith(f"{item_id}-") and name not in names:
            names.append(name)
    folder = tasks_rel.replace("\\", "/")
    return [f"{folder}/attachments/{name}" for name in names]
