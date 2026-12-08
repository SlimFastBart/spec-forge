"""The red gate of the test author step (DECISIONS 112): quality, base run, decision, retry, stop, lock."""

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from spec_forge.author_gate import make_red_check
from spec_forge.author_run import run_author
from spec_forge.file_blocks import FileMarkers
from spec_forge.red_gate import RedItem
from spec_forge.review_run import RunAgent
from spec_forge.test_author import AuthorSettings

MARKERS = FileMarkers(open="<<<FILE {path}>>>", end="<<<END>>>")
SETTINGS = AuthorSettings(
    enabled=True,
    write_globs=("Tests/Scenarios/{id}-*.json",),
    lock="Docs/Reports/testlock-{id}.txt",
    markers=MARKERS,
)
SPEC = "# Task 001\n\n## Acceptance criteria\n1. the popup shows the score\n"
SCENARIO = '{"id": "001-popup", "steps": [{"do": "expect", "path": "ui.score", "equals": 1}]}'
REPLY = f"<<<FILE Tests/Scenarios/001-popup.json>>>\n{SCENARIO}\n<<<END>>>\n"
FAIL_LINES = ["SCENARIO FAIL 001-popup events abc steps 1/1", "EXPECT ui.score FAIL"]
PASS_LINES = ["SCENARIO PASS 001-popup"]


def project(tmp_path: Path) -> Path:
    (tmp_path / "Docs/Tasks").mkdir(parents=True)
    (tmp_path / "Docs/Tasks/001-popup.md").write_text(SPEC)
    return tmp_path


def agent(calls: list[list[str]]) -> RunAgent:
    def run(argv: Sequence[str], log: Path) -> int:
        calls.append(list(argv))
        log.write_text(json.dumps({"type": "result", "result": REPLY}) + "\n", encoding="utf-8")
        return 0

    return run


def red_check(root: Path, runs: list[Sequence[str]]) -> Callable[[Sequence[str]], list[RedItem]]:
    seen: list[str] = []

    def run_base(file: str) -> Sequence[str]:
        seen.append(file)
        return runs[min(len(seen) - 1, len(runs) - 1)]

    return make_red_check(root, "001", SETTINGS, SPEC, {}, run_base)


def test_a_scenario_that_fails_at_base_is_accepted_and_locked(tmp_path: Path) -> None:
    root = project(tmp_path)
    result = run_author(root, "001", SETTINGS, agent([]), check=red_check(root, [FAIL_LINES]))
    assert result.status == "ok" and result.files == ["Tests/Scenarios/001-popup.json"]
    assert (root / "Docs/Reports/testlock-001.txt").is_file()


def test_a_scenario_that_passes_at_base_is_sent_back_once_then_stops_and_leaves_the_repo(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    result = run_author(root, "001", SETTINGS, agent(calls), check=red_check(root, [PASS_LINES]))
    assert result.status == "stop" and result.note == "test author failed: scenario passes at base"
    assert len(calls) == 2
    assert "must fail until the feature exists" in (root / "Docs/Reports/testauthor-brief-001.md").read_text()
    assert not (root / "Tests/Scenarios/001-popup.json").exists()
    assert (root / "Docs/Reports/testauthor-stopped-001/Tests/Scenarios/001-popup.json").is_file()
    assert not (root / "Docs/Reports/testlock-001.txt").exists()


def test_passing_once_then_failing_is_accepted_on_the_second_run(tmp_path: Path) -> None:
    root = project(tmp_path)
    result = run_author(root, "001", SETTINGS, agent([]), check=red_check(root, [PASS_LINES, FAIL_LINES]))
    assert result.status == "ok"


def test_a_red_base_stops_without_asking_the_author_again(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    broken = ["SCENARIO: FAIL", "BUILD: FAIL compile error"]
    result = run_author(root, "001", SETTINGS, agent(calls), check=red_check(root, [broken]))
    assert result.status == "stop" and result.note.startswith("base not green:")
    assert len(calls) == 1


def test_the_quality_check_runs_when_a_step_catalogue_is_given(tmp_path: Path) -> None:
    root = project(tmp_path)
    bad = '{"id": "001-popup", "steps": [{"do": "teleport"}]}'
    (root / "Tests/Scenarios").mkdir(parents=True)
    (root / "Tests/Scenarios/001-popup.json").write_text(bad)
    catalogue = {"steps": [{"name": "expect", "kind": "expect"}], "statePaths": ["ui.score"], "events": []}
    items = make_red_check(root, "001", SETTINGS, SPEC, catalogue, lambda file: FAIL_LINES)(
        ["Tests/Scenarios/001-popup.json"]
    )
    assert items[0].id == "001-popup" and any("unknown step 'teleport'" in p for p in items[0].problems)
