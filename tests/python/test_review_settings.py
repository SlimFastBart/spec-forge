"""Review settings, reviewer model and what happens after a job (DECISIONS 066).

Port of Read-ReviewSettings, Get-ReviewModel and Get-ReviewState (core/review_lib.ps1)."""

import json
from pathlib import Path

from spec_forge.review import ReviewSettings, read_review_settings, review_model, review_state

SPEC = "# Task 010: T\nStatus: todo   Depends on: none   Model: sonnet   Profile: quick\n"


def test_no_file_or_no_review_object_means_no_review(tmp_path: Path) -> None:
    assert read_review_settings(tmp_path / "session.json").enabled is False
    path = tmp_path / "session.json"
    path.write_text("{}", encoding="utf-8")
    assert read_review_settings(path).enabled is False
    path.write_text("not json", encoding="utf-8")
    assert read_review_settings(path) == ReviewSettings()


def test_the_review_object_turns_it_on_with_defaults(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"review": {}}), encoding="utf-8")
    settings = read_review_settings(path)
    assert settings.enabled is True
    assert (settings.turns, settings.max_five, settings.skill, settings.model) == (25, 85, "review", "")
    assert settings.new_paths == ("Scripts/", "Scenes/", "Tests/", "agent/core/", "Docs/")


def test_given_keys_replace_the_defaults(tmp_path: Path) -> None:
    review = {
        "model": "haiku",
        "turns": 10,
        "maxFivePercent": 0,
        "skill": "audit",
        "allowed": ["Docs/"],
        "testDirs": ["Tests/"],
        "newPaths": ["src/"],
        "scenarioGlob": "s/*.md",
    }
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"review": review}), encoding="utf-8")
    settings = read_review_settings(path)
    assert (settings.model, settings.turns, settings.max_five, settings.skill) == ("haiku", 10, 0, "audit")
    assert settings.allowed == ("Docs/",) and settings.test_dirs == ("Tests/",) and settings.new_paths == ("src/",)
    assert settings.scenario_glob == "s/*.md"


def test_the_setting_wins_over_the_builder_model() -> None:
    assert review_model("sonnet", "haiku") == "haiku"
    assert review_model("sonnet") == "sonnet"


def test_review_state_after_a_job() -> None:
    assert review_state("review-010", SPEC, "GREEN", 10, 85) == "off"
    assert review_state("010", SPEC, "RED", 10, 85) == "none"
    assert review_state("010", SPEC, "GREEN", 10, 85) == "run"
    assert review_state("010", SPEC, "NEEDS-EYES", None, 85) == "run"
    assert review_state("010", SPEC, "GREEN", 85, 85) == "skip"
    assert review_state("010", SPEC.replace("Profile:", "Review: no   Profile:"), "GREEN", 10, 85) == "off"


def test_an_empty_skill_in_the_session_file_is_kept_so_no_skill_is_named(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    path.write_text('{"review": {"skill": ""}}', encoding="utf-8")
    assert read_review_settings(path).skill == ""
    path.write_text('{"review": {}}', encoding="utf-8")
    assert read_review_settings(path).skill == "review"
