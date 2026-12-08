"""One analysis run: the model command, and what the tracker gets afterwards (DECISIONS 048).

analysis_argv builds the command: the builder command, the analysis prompt, the model, and tools that may read and
write only under the drafts folder, with no Bash. finish_analysis reads the draft and sets the item's flow, analysis
path, question count and (on failure) the note. run_analysis runs the command into a log and then finishes.
Port of the core steps of Invoke-Analyze (core/agent.ps1).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from spec_forge.analysis import analysis_flow, analysis_prompt
from spec_forge.analyst_writes import analyst_writes, disallowed_writes, stop_note
from spec_forge.drafts import draft_questions
from spec_forge.runner import run_to_log
from spec_forge.tracker import update_item

FAILED_NOTE = "analysis failed: no valid draft (flow: ready|needs-answers missing)"


def analysis_argv(item_id: str, tasks_rel: str, model: str, builder_cmd: Sequence[str]) -> list[str]:
    allowed = f"Read,Grep,Glob,Write({tasks_rel}/drafts/**),Edit({tasks_rel}/drafts/**)"
    return [
        *builder_cmd,
        "-p",
        analysis_prompt(item_id, tasks_rel),
        "--model",
        model,
        "--allowedTools",
        allowed,
        "--disallowedTools",
        "Bash",
        "--output-format",
        "stream-json",
        "--verbose",
    ]


def finish_analysis(
    tracker: Path,
    lock: Path,
    item_id: str,
    draft: Path,
    tasks_rel: str,
    answer_rounds: int,
    max_rounds: int,
    now: datetime,
) -> str:
    """Set the item's flow from the draft. Returns the flow."""
    text = draft.read_bytes().decode("utf-8") if draft.exists() else ""
    flow = analysis_flow(text, answer_rounds=answer_rounds, max_rounds=max_rounds)
    if flow == "idea":
        update_item(tracker, item_id, {"flow": "idea", "note": FAILED_NOTE}, lock=lock, now=now)
        return flow
    fields = {
        "flow": flow,
        "analysis": f"{tasks_rel}/drafts/{item_id}-analysis.md",
        "question_count": len(draft_questions(text)),
    }
    update_item(tracker, item_id, fields, lock=lock, now=now)
    return flow


def run_analysis(
    item_id: str,
    tracker: Path,
    lock: Path,
    draft: Path,
    tasks_rel: str,
    model: str,
    builder_cmd: Sequence[str],
    answer_rounds: int,
    max_rounds: int,
    now: datetime,
    cwd: Path,
    log: Path,
) -> str:
    """Run the analyst once. A write outside its own draft stops it as idea; otherwise finish from the draft."""
    argv = analysis_argv(item_id, tasks_rel, model, builder_cmd)
    run_to_log(argv, log, cwd=cwd)
    bad = disallowed_writes(analyst_writes(log.read_text(encoding="utf-8").splitlines()), item_id)
    if bad:
        update_item(tracker, item_id, {"flow": "idea", "note": stop_note(bad)}, lock=lock, now=now)
        return "idea"
    return finish_analysis(tracker, lock, item_id, draft, tasks_rel, answer_rounds, max_rounds, now)
