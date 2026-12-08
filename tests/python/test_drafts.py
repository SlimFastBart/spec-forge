"""Draft parsing and the flow of an idea (DECISIONS 043). Port of the pure functions in core/dispatch_lib.ps1:
Get-Slug, Get-DraftFlow, Get-DraftSection, Get-DraftSpecResult, Get-DraftQuestions, Get-DraftEstimate,
Test-AutoAllowed, Get-NextFlow and Get-FlowEventForVerdict."""

import pytest

from spec_forge.drafts import (
    auto_allowed,
    draft_estimate,
    draft_flow,
    draft_questions,
    draft_section,
    draft_spec,
    flow_event_for_verdict,
    next_flow,
    slug,
)

DRAFT = """---
flow: ready
---
## Understanding
We want the button to be bigger.

## Proposed spec
```
# Bigger button
Goal: bigger
## Scope
inside the spec
```

## Questions
1. Which size? Options: A) small; B) large (default: B; why: matches the board)
2. Keep the colour? (default: yes)

## Estimate
haiku
"""


def test_the_flow_comes_from_the_front_matter() -> None:
    assert draft_flow(DRAFT) == "ready"
    assert draft_flow("no front matter") == ""
    assert draft_flow("---\nflow: other\n---\n") == ""


def test_a_section_stops_at_the_next_heading_but_not_inside_a_fence() -> None:
    spec_section = draft_section(DRAFT, "Proposed spec")
    assert "## Scope" in spec_section
    assert "## Questions" not in spec_section


def test_the_spec_is_the_one_fenced_block() -> None:
    assert draft_spec(DRAFT).startswith("# Bigger button")


def test_two_spec_blocks_are_an_error() -> None:
    text = "## Proposed spec\n```\na\n```\n```\nb\n```\n"
    assert draft_spec(text) == ""


def test_no_spec_block_is_an_error() -> None:
    assert draft_spec("## Proposed spec\nprose only\n") == ""


def test_questions_keep_options_default_and_why() -> None:
    questions = draft_questions(DRAFT)
    assert [q.n for q in questions] == [1, 2]
    assert questions[0].q == "Which size?"
    assert [(o.key, o.text) for o in questions[0].options] == [("A", "small"), ("B", "large")]
    assert questions[0].default == "B"
    assert questions[0].why == "matches the board"
    assert questions[1].options == ()
    assert questions[1].default == "yes"


def test_the_estimate_is_haiku_or_sonnet() -> None:
    assert draft_estimate(DRAFT) == "haiku"
    assert draft_estimate("## Estimate\nunknown\n") == ""


@pytest.mark.parametrize(
    ("priority", "kind", "draft", "expected"),
    [
        ("P3", "fix", "## Estimate\nhaiku\n", True),
        ("P3", "docs", "## Estimate\nhaiku\n", True),
        ("P1", "fix", "## Estimate\nhaiku\n", False),
        ("P3", "feature", "## Estimate\nhaiku\n", False),
        ("P3", "fix", DRAFT, False),
        ("P3", "fix", "## Estimate\nsonnet\n", False),
    ],
)
def test_auto_send_only_for_small_fixes_with_no_questions(priority: str, kind: str, draft: str, expected: bool) -> None:
    assert auto_allowed(priority, kind, draft) is expected


@pytest.mark.parametrize(
    ("flow", "event", "expected"),
    [
        ("idea", "send", "analysing"),
        ("", "send", "analysing"),
        ("analysing", "questions", "needs-answers"),
        ("ready", "approve", "queued"),
        ("running", "needs-eyes", "review"),
        ("review", "redo", "running"),
        ("done", "send", ""),
        ("idea", "approve", ""),
    ],
)
def test_flow_transitions(flow: str, event: str, expected: str) -> None:
    assert next_flow(flow, event) == expected


def test_a_verdict_maps_to_a_flow_event() -> None:
    assert flow_event_for_verdict("NEEDS-EYES") == "needs-eyes"
    assert flow_event_for_verdict("OK") == ""


def test_slugs_are_short_lowercase_words() -> None:
    assert slug("Hello, World!! Test") == "hello-world-test"
    assert slug("!!!") == "task"
    assert len(slug("a" * 60)) == 40
