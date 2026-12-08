"""What the analyst wrote: the files its write-type tool calls named (DECISIONS 049).

Port of Get-AnalystWrites, Get-DisallowedAnalystWrites and Format-AnalysisStopNote
(core/agent.ps1, core/dispatch_lib.ps1).
The analyst's own draft and its questions file are the only allowed writes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

_WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
_STOP_NOTE_MAX = 900


def analyst_writes(lines: Iterable[str]) -> list[str]:
    """The file paths of the write-type tool calls in a stream-json log. Lines that are not JSON are skipped."""
    paths: list[str] = []
    for line in lines:
        if not any(f'"name": "{tool}"' in line or f'"name":"{tool}"' in line for tool in _WRITE_TOOLS):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        content = record.get("message", {}).get("content", [])
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict) or part.get("type") != "tool_use" or part.get("name") not in _WRITE_TOOLS:
                continue
            tool_input = part.get("input", {})
            path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
            paths.append(str(path))
    return paths


def disallowed_writes(paths: Iterable[str], item_id: str) -> list[str]:
    """The paths that are neither the item's own draft nor its questions file (any separator)."""
    allowed = re.compile(
        rf"(^|/)drafts/{re.escape(item_id)}-analysis\.md$|(^|/)drafts/{re.escape(item_id)}\.questions[^/]*$"
    )
    return [path for path in paths if not allowed.search(path.replace("\\", "/"))]


def stop_note(bad: list[str]) -> str:
    note = f"analysis stopped: it changed files outside drafts: {', '.join(bad)}"
    return note[:_STOP_NOTE_MAX]
