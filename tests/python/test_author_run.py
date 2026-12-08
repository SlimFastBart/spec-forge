"""The test author step before the builder (DECISIONS 111): session, reply check, retry, written files, lock."""

import json
from collections.abc import Sequence
from pathlib import Path

from spec_forge.author_run import run_author
from spec_forge.file_blocks import FileMarkers
from spec_forge.review_run import RunAgent
from spec_forge.test_author import AuthorSettings

MARKERS = FileMarkers(open="<<<FILE {path}>>>", end="<<<END>>>")
SETTINGS = AuthorSettings(
    enabled=True,
    model="opus",
    turns=11,
    write_globs=("Tests/Scenarios/{id}-*.json",),
    lock="Docs/Reports/testlock-{id}.txt",
    steps="Docs/steps.md",
    examples=("Tests/example.json",),
    markers=MARKERS,
)
SPEC = "# Task 001\n\n## Acceptance criteria\n1. the popup shows the score\n"
GOOD = '<<<FILE Tests/Scenarios/001-popup.json>>>\n{"id": "001-popup"}\n<<<END>>>\n'


def project(tmp_path: Path) -> Path:
    (tmp_path / "Docs/Tasks").mkdir(parents=True)
    (tmp_path / "Docs/Reports").mkdir(parents=True)
    (tmp_path / "Docs/Tasks/001-popup.md").write_text(SPEC)
    return tmp_path


def agent(replies: list[str], calls: list[list[str]]) -> RunAgent:
    def run(argv: Sequence[str], log: Path) -> int:
        calls.append(list(argv))
        reply = replies[min(len(calls) - 1, len(replies) - 1)]
        log.write_text(json.dumps({"type": "result", "result": reply}) + "\n", encoding="utf-8")
        return 0

    return run


def test_a_good_reply_is_written_and_locked(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    result = run_author(root, "001", SETTINGS, agent([GOOD], calls))
    assert result.status == "ok" and result.files == ["Tests/Scenarios/001-popup.json"]
    assert (root / "Tests/Scenarios/001-popup.json").read_text() == '{"id": "001-popup"}\n'
    lock = (root / "Docs/Reports/testlock-001.txt").read_text()
    assert lock.rstrip().endswith("\tTests/Scenarios/001-popup.json")
    argv = calls[0]
    assert argv[argv.index("--model") + 1] == "opus" and argv[argv.index("--max-turns") + 1] == "11"
    assert "Read,Grep,Glob,Skill" in argv
    brief = (root / "Docs/Reports/testauthor-brief-001.md").read_text()
    assert "Test author brief for task 001" in brief and "the popup shows the score" in brief


def test_a_bad_reply_is_sent_back_once_with_the_problem(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    result = run_author(root, "001", SETTINGS, agent(["no blocks here", GOOD], calls))
    assert result.status == "ok" and len(calls) == 2
    assert "no file block in the reply" in (root / "Docs/Reports/testauthor-brief-001.md").read_text()


def test_two_bad_replies_stop_the_author_and_move_nothing_into_the_repo(tmp_path: Path) -> None:
    root = project(tmp_path)
    outside = "<<<FILE src/evil.py>>>\nx\n<<<END>>>\n"
    result = run_author(root, "001", SETTINGS, agent([outside], []))
    assert result.status == "stop" and result.note.startswith("test author failed:")
    assert not (root / "src/evil.py").exists() and not (root / "Docs/Reports/testlock-001.txt").exists()


def test_a_disabled_author_does_nothing(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    result = run_author(root, "001", AuthorSettings(), agent([GOOD], calls))
    assert result.status == "off" and calls == [] and result.files == []
