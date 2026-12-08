"""The analysis prompt and the flow an analysis ends in (DECISIONS 047).

Port of Get-AnalyzePrompt (core/agent.ps1) and Complete-Analysis (core/dispatch_lib.ps1), without the
model policy, the screenshot and attachment notes, the small-card rule and the path checks, which stay for later.
"""

from spec_forge.analysis import analysis_flow, analysis_prompt

READY = "---\nflow: ready\n---\n## Proposed spec\n```\n# t\n```\n"
ASKS = "---\nflow: needs-answers\n---\n## Questions\n1. Which? (default: A)\n"


def test_the_prompt_names_the_item_the_instructions_and_the_one_file_it_may_write() -> None:
    prompt = analysis_prompt("a10", tasks_rel="Docs/Tasks")
    assert "tracker item a10" in prompt
    assert "defaults/claude-config/commands/analyze.md" in prompt
    assert "Docs/Tasks/drafts/a10-analysis.md" in prompt
    assert "do not ask questions in chat" in prompt
    assert "Never touch code, tests, .claude or QUEUE.md" in prompt


def test_a_draft_without_a_flow_fails_as_idea() -> None:
    assert analysis_flow("no front matter", answer_rounds=0, max_rounds=2) == "idea"


def test_a_ready_draft_stays_ready() -> None:
    assert analysis_flow(READY, answer_rounds=0, max_rounds=2) == "ready"


def test_open_questions_within_the_round_limit_wait_for_answers() -> None:
    assert analysis_flow(ASKS, answer_rounds=1, max_rounds=2) == "needs-answers"


def test_open_questions_at_the_round_limit_become_ready_with_defaults() -> None:
    assert analysis_flow(ASKS, answer_rounds=2, max_rounds=2) == "ready"
