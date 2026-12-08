"""Port of tests/model_policy.Tests.ps1 and tests/select_model.Tests.ps1 (DECISIONS 009).

Same cases as the Pester files; those stay until this port is trusted.
"""

from typing import Any

from spec_forge.model_policy import (
    BuilderPick,
    EscalationDecision,
    EscalationStep,
    get_capped_model,
    get_escalation_decision,
    get_escalation_step,
    select_builder_model,
    select_model,
)


def test_capped_keeps_choice_at_or_below_ceiling() -> None:
    assert get_capped_model("haiku", "opus") == "haiku"
    assert get_capped_model("sonnet", "sonnet") == "sonnet"


def test_capped_lowers_choice_above_ceiling() -> None:
    assert get_capped_model("opus", "sonnet") == "sonnet"


def test_step_moves_haiku_to_sonnet_when_allowed() -> None:
    assert get_escalation_step("haiku", "opus") == EscalationStep("sonnet", False)


def test_step_is_blocked_when_next_step_is_above_ceiling() -> None:
    # The owner capped builds at sonnet: a sonnet RED cannot go to opus.
    assert get_escalation_step("sonnet", "sonnet") == EscalationStep("", True)


def test_step_has_no_next_from_opus() -> None:
    assert get_escalation_step("opus", "opus") == EscalationStep("", False)


def test_red_without_cause_line_escalates_as_capability() -> None:
    assert get_escalation_decision("haiku", "Verdict: RED") == EscalationDecision(True, "capability")


def test_spec_cause_does_not_escalate() -> None:
    assert get_escalation_decision("haiku", "Verdict: RED\nCause: spec") == EscalationDecision(False, "spec")


def test_dependency_cause_does_not_escalate() -> None:
    result = get_escalation_decision("sonnet", "Verdict: RED\nCause: dependency")
    assert result == EscalationDecision(False, "dependency")


def test_environment_problem_in_prose_is_recognised() -> None:
    text = "Verdict: RED. environment problem: the Godot binary is missing"
    assert get_escalation_decision("haiku", text) == EscalationDecision(False, "environment")


def test_opus_never_escalates() -> None:
    assert get_escalation_decision("opus", "Verdict: RED") == EscalationDecision(False, "top model")


def test_builder_uses_the_owner_setting() -> None:
    assert select_builder_model("sonnet") == BuilderPick("sonnet", "setting: sonnet")


def test_builder_unknown_setting_falls_back_to_opus() -> None:
    assert select_builder_model("gpt").model == "opus"


def test_no_rule_fired_defaults_to_sonnet(policy: dict[str, Any]) -> None:
    pick = select_model({}, policy)
    assert pick.model == "sonnet"
    assert pick.reason == "no rule fired, default sonnet"
    assert pick.fired == ()


def test_docs_task_with_one_file_picks_haiku(policy: dict[str, Any]) -> None:
    pick = select_model({"kind": "docs", "files": 1}, policy)
    assert pick.model == "haiku"
    assert pick.haiku == 5  # kind-docs-art-data 3 + few-files 2
    assert "haiku 5 vs sonnet 0" in pick.reason


def test_tie_between_haiku_and_sonnet_picks_sonnet(policy: dict[str, Any]) -> None:
    # haiku: ui-tweak 2 + few-files 2 = 4; sonnet: many-criteria 4 = 4
    pick = select_model({"uiTweak": True, "files": 1, "criteria": 6}, policy)
    assert (pick.haiku, pick.sonnet) == (4, 4)
    assert pick.model == "sonnet"


def test_owner_flag_picks_opus(policy: dict[str, Any]) -> None:
    pick = select_model({"ownerFlag": True}, policy)
    assert pick.model == "opus"
    assert pick.opus == 10


def test_opus_tie_with_sonnet_picks_opus(policy: dict[str, Any]) -> None:
    # opus: cross-cutting 8; sonnet: unclear-scope 4 + many-criteria 4 = 8
    pick = select_model({"files": 9, "criteria": 6, "unclear": True}, policy)
    assert (pick.opus, pick.sonnet) == (8, 8)
    assert pick.model == "opus"


def test_opus_does_not_win_when_sonnet_outweighs_it(policy: dict[str, Any]) -> None:
    # opus 8 (cross-cutting); sonnet 11 (hard-kind 6 + many-deps 5)
    pick = select_model({"files": 9, "hardKind": True, "deps": 4}, policy)
    assert (pick.opus, pick.sonnet) == (8, 11)
    assert pick.model == "sonnet"


def test_opus_does_not_win_when_haiku_outweighs_it(policy: dict[str, Any]) -> None:
    # haiku 9 (kind-docs 3 + constants 3 + tracker-docs 3); opus 8 (cross-cutting)
    pick = select_model({"kind": "docs", "constants": True, "trackerDocs": True, "files": 9}, policy)
    assert (pick.haiku, pick.opus) == (9, 8)
    assert pick.model == "haiku"


def test_opus_does_not_win_a_tie_with_haiku(policy: dict[str, Any]) -> None:
    # haiku 8 (kind-docs 3 + constants 3 + ui-tweak 2); opus 8 (cross-cutting)
    pick = select_model({"kind": "docs", "constants": True, "uiTweak": True, "files": 9}, policy)
    assert (pick.haiku, pick.opus) == (8, 8)
    assert pick.model == "haiku"


def test_fired_rule_names_are_listed(policy: dict[str, Any]) -> None:
    pick = select_model({"kind": "docs", "files": 1}, policy)
    assert "kind-docs-art-data" in pick.fired
    assert "few-files" in pick.fired
