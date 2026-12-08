"""The analysis prompt and the flow an analysis ends in (DECISIONS 047).

Port of Get-AnalyzePrompt (core/agent.ps1) and Complete-Analysis (core/dispatch_lib.ps1). Not ported yet: the model
policy lines, the screenshot and attachment notes, the small-card rule, the path checks, the auto-approval and the
note on a failed analysis. The caller keeps those steps until they are ported.
"""

from __future__ import annotations

from spec_forge.drafts import draft_flow


def analysis_prompt(item_id: str, tasks_rel: str = "Docs/Tasks") -> str:
    """The instructions the analyst gets for one tracker item. It may write only its own draft."""
    return (
        "You are the analyst in this repo's automated workflow. "
        "Read defaults/claude-config/commands/analyze.md and follow it exactly for tracker item "
        f"{item_id}. You may write only {tasks_rel}/drafts/{item_id}-analysis.md. "
        "Nobody is watching: do not ask questions in chat, put them in the Questions section of the draft. "
        "Never touch code, tests, .claude or QUEUE.md. "
        "Keep the proposed spec short: Goal, the exact files and line ranges to touch (read the code so the builder "
        "does not search), 3 to 5 acceptance criteria; put Lane: fast in its header line when you expect at most "
        "3 files and no new behaviour."
    )


def analysis_flow(draft: str, answer_rounds: int, max_rounds: int) -> str:
    """The flow an analysis ends in, from its draft. A draft with no flow fails as idea. Open questions move to
    ready (their defaults are assumed) once the answer rounds reach the limit."""
    flow = draft_flow(draft)
    if not flow:
        return "idea"
    if flow == "needs-answers" and answer_rounds >= max_rounds:
        return "ready"
    return flow
