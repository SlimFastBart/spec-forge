"""Approve a draft: numbered spec, queue row, queue order, tracker flow and job file (DECISIONS 057 to 060).

Port of Approve-DraftUnlocked and the spec header rewrite (core/dispatch_lib.ps1). The branch words and the screenshots
line (spec_text.py) go in before the spec lint (lint.py), which runs before anything is written.
The numbering lock covers the number, the spec, the queue row, the order and the job file; the tracker is updated
after it is released, because update_item takes the same lock (DECISIONS 051, 054).
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from spec_forge.draft_checks import draft_front
from spec_forge.drafts import draft_estimate, draft_spec_result, slug
from spec_forge.lint import format_spec_lint, spec_lint
from spec_forge.numbering import create_job_file, next_task_number, numbering_lock
from spec_forge.queue_order import move_in_order
from spec_forge.queue_rows import format_queue_row, get_queue_cells
from spec_forge.spec_text import add_screenshots_line, item_branch, item_image_paths, set_branch_words
from spec_forge.tracker import TrackerError, read_tracker, update_item

MODELS = ("haiku", "sonnet", "opus")
_PLACEHOLDERS = (
    ("owner decides", r"(?i)owner decides"),
    ("TBD", r"\bTBD\b"),
    ("???", r"\?\?\?"),
    ("NNN", r"\bNNN\b"),
)
_TITLE = re.compile(r"^#\s*Task\s*\S*?:\s*(.+)$")


class ApproveError(ValueError):
    pass


def spec_placeholders(spec: str) -> list[str]:
    """The open values left in a spec, by name. NNN in the title line is the template's own and does not count."""
    hits: list[str] = []
    for index, line in enumerate(spec.splitlines()):
        if index == 0 and re.match(r"#\s*Task\s", line):
            line = line.replace("NNN", "")
        for name, pattern in _PLACEHOLDERS:
            if name not in hits and re.search(pattern, line):
                hits.append(name)
    return hits


def build_spec(spec: str, num: str, item_title: str, item_id: str, dep: str, model: str | None) -> str:
    """The spec with its title line and header set for the new task: Status todo, Depends on, Tracker, Model."""
    lines = spec.rstrip().splitlines()
    title = item_title
    match = _TITLE.match(lines[0]) if lines else None
    if match is not None:
        title = match.group(1).strip()
        lines[0] = f"# Task {num}: {title}"
    else:
        lines = [f"# Task {num}: {title}", ""] + lines
    header = next((i for i, line in enumerate(lines[:8]) if line.startswith("Status:")), -1)
    if header < 0:
        lines = [lines[0], "", "Status: todo   Depends on: none   Tracker: none"] + lines[1:]
        header = 2
    line = re.sub(r"^Status:\s*\S+", "Status: todo", lines[header])
    if "Depends on:" in line:
        line = re.sub(r"Depends on:\s*[^\s,]+(?:\s*,\s*\d{3})*", f"Depends on: {dep}", line)
    else:
        line += f"   Depends on: {dep}"
    if "Tracker:" in line:
        line = re.sub(
            r"Tracker:\s*[a-z]\d{2,3}(?:\s*,\s*[a-z]\d{2,3})*|Tracker:\s*(?:none|<[^>]*>)", f"Tracker: {item_id}", line
        )
    else:
        line += f"   Tracker: {item_id}"
    if model:
        line = re.sub(r"Model:\s*\S+", f"Model: {model}", line) if "Model:" in line else line + f"   Model: {model}"
    lines[header] = line
    return "\n".join(lines) + "\n"


def _last_done(queue: Path) -> str:
    dep = "none"
    if not queue.exists():
        return dep
    for line in queue.read_bytes().decode("utf-8").splitlines():
        cells = get_queue_cells(line)
        if cells is not None and len(cells) >= 3 and cells[2] == "done":
            dep = cells[0]
    return dep


def _queue_states(queue: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for line in queue.read_bytes().decode("utf-8").splitlines() if queue.exists() else []:
        cells = get_queue_cells(line)
        if cells is not None and len(cells) >= 3:
            rows.append((cells[0], cells[2]))
    return rows


def _write_queue_row(queue: Path, num: str, file: str) -> None:
    """Replace the row with this number, or append one. The file's line endings are kept."""
    text = queue.read_bytes().decode("utf-8") if queue.exists() else ""
    newline = "\r\n" if "\r\n" in text else "\n"
    row = format_queue_row(num, file, "todo", "", "")
    lines = text.splitlines()
    for index, line in enumerate(lines):
        cells = get_queue_cells(line)
        if cells is not None and cells and cells[0] == num:
            lines[index] = row
            break
    else:
        lines.append(row)
    queue.write_bytes((newline.join(lines) + newline).encode("utf-8"))


def approve_draft(
    tasks: Path,
    reports: Path,
    inbox: Path,
    tracker: Path,
    lock: Path,
    order: Path,
    item_id: str,
    now: datetime,
    tasks_rel: str = "Docs/Tasks",
) -> str:
    """Approve a ready or reviewed draft and return the new task number. Refuses, with nothing written, when the
    item is not ready or review, the draft is missing or has no single spec, or the spec still has open values."""
    data = read_tracker(tracker)
    entry = next((item for item in data["items"] if item.get("id") == item_id), None)
    if entry is None:
        raise TrackerError("not found")
    if entry.get("flow", "idea") not in ("ready", "review"):
        raise ApproveError(f"{item_id} is not ready")
    draft_path = tasks / "drafts" / f"{item_id}-analysis.md"
    if not draft_path.exists():
        raise ApproveError("no draft")
    text = draft_path.read_bytes().decode("utf-8")
    spec, error = draft_spec_result(text)
    if error:
        raise ApproveError(error)
    if not spec.strip():
        raise ApproveError("draft has no proposed spec")
    open_values = spec_placeholders(spec)
    if open_values:
        raise ApproveError(f"the proposed spec still has open values: {', '.join(open_values)}")
    model = draft_front(text, "model")
    if model not in MODELS:
        model = draft_estimate(text)
    title = str(entry.get("title", ""))
    queue = tasks / "QUEUE.md"
    with numbering_lock(tasks):
        num = next_task_number(tasks, reports, queue)
        dep = _last_done(queue)
        match = _TITLE.match(spec.strip().splitlines()[0]) if spec.strip() else None
        spec_title = match.group(1).strip() if match else title
        file = f"{num}-{slug(spec_title)}.md"
        target = tasks / file
        if target.exists():
            raise ApproveError(f"{file} exists")
        body = build_spec(spec, num, title, item_id, dep, model if model in MODELS else None)
        base, trial = item_branch(str(entry.get("branch", "")))
        if base or trial:
            body = set_branch_words(body, base, trial)
        body = add_screenshots_line(body, item_image_paths(entry, tasks_rel))
        hard = [hit for hit in spec_lint(body, file, others=[p.name for p in tasks.glob("*.md")]) if hit.hard]
        if hard:
            raise ApproveError(format_spec_lint(hard))
        target.write_text(body, encoding="utf-8", newline="\n")
        _write_queue_row(queue, num, file)
        move_in_order(order, _queue_states(queue), job=num, to="todo")
        create_job_file(inbox, num)
    update_item(tracker, item_id, {"flow": "queued"}, lock=lock, now=now)
    return num
