"""Spec lint: hard refusals and soft warnings on a task spec (DECISIONS 058).

Port of Test-SpecLint and Format-SpecLint (core/dispatch_lib.ps1)."""

from spec_forge.lint import LintHit, format_spec_lint, spec_lint

GOOD = """# Task 010: Make the thing
Status: todo   Depends on: none   Model: sonnet   Profile: quick   Turns: 40

## Goal

Keep it small.

## Acceptance criteria

- the button works
"""


def messages(hits: list[LintHit]) -> list[str]:
    return [hit.msg for hit in hits]


def hard(text: str, **kwargs: object) -> list[str]:
    return [hit.msg for hit in spec_lint(text, **kwargs) if hit.hard]  # type: ignore[arg-type]


def test_a_complete_spec_has_no_hits() -> None:
    assert spec_lint(GOOD, file="010-make-the-thing.md") == []


def test_a_missing_header_is_a_hard_refusal() -> None:
    assert hard("# Task 010: X\n\n## Acceptance criteria\n\n- ok\n") == [
        "no header line (Status: Depends on: Model: Profile:) in the first 8 lines"
    ]


def test_each_required_header_key_is_checked() -> None:
    text = GOOD.replace("   Model: sonnet", "").replace("   Profile: quick", "")
    assert hard(text) == ["header has no Model:", "header has no Profile:"]


def test_model_must_be_a_known_one() -> None:
    assert hard(GOOD.replace("Model: sonnet", "Model: gpt")) == ["Model 'gpt' is not haiku, sonnet or opus"]


def test_turns_must_be_between_20_and_150() -> None:
    assert hard(GOOD.replace("Turns: 40", "Turns: 5")) == ["Turns '5' is not a number in 20..150"]
    assert hard(GOOD.replace("Turns: 40", "Turns: 150")) == []


def test_acceptance_criteria_section_is_required() -> None:
    assert hard(GOOD.replace("## Acceptance criteria", "## Notes")) == ["no ## Acceptance criteria section"]


def test_an_unclosed_fence_is_a_hard_refusal() -> None:
    assert hard(GOOD + "\n```\nnever closed\n") == ["code fence opened here is never closed"]


def test_open_values_in_criteria_are_soft_warnings() -> None:
    hits = spec_lint(GOOD.replace("the button works", "the button works, TBD"))
    assert [(hit.hard, hit.msg) for hit in hits] == [(False, "criterion is not testable: TBD")]


def test_a_game_profile_needs_a_check_in_game_section() -> None:
    hits = spec_lint(GOOD.replace("Profile: quick", "Profile: ui"))
    assert [(hit.hard, hit.msg) for hit in hits] == [(False, "game task (Profile ui) has no ## Check in game section")]


def test_a_number_used_by_another_file_is_a_hard_refusal() -> None:
    others = ["010-other.md"]
    assert hard(GOOD, file="010-make-the-thing.md", others=others) == ["number 010 is also used by 010-other.md"]


def test_review_must_be_yes_or_no() -> None:
    hits = spec_lint(GOOD.replace("Turns: 40", "Turns: 40   Review: maybe"))
    assert messages(hits) == ["Review 'maybe' is not yes or no"]


def test_unknown_skills_are_soft_when_a_list_is_given() -> None:
    text = GOOD.replace("Status:", "Skills: fancy, xlsx\nStatus:", 1)
    assert messages(spec_lint(text, skills=["xlsx"])) == ["skill 'fancy' has no folder in the skills source"]
    assert spec_lint(text) == []


def test_format_joins_the_hits_with_their_lines() -> None:
    hits = spec_lint(GOOD.replace("Model: sonnet", "Model: gpt").replace("Turns: 40", "Turns: 5"))
    assert format_spec_lint([hit for hit in hits if hit.hard]) == (
        "spec lint: line 2: Model 'gpt' is not haiku, sonnet or opus; line 2: Turns '5' is not a number in 20..150"
    )
