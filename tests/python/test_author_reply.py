"""Test author settings, start arguments, the reply check, the retry and the probe line (DECISIONS 076).

Port of Read-AuthorSettings, Get-TestAuthorArgs, Get-TestAuthorPath, Get-AuthorReplyCheck, Receive-AuthorReply and
Get-ProbeResult (core/testauthor_lib.ps1)."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from spec_forge.file_blocks import FileMarkers
from spec_forge.test_author import (
    AuthorSettings,
    author_args,
    author_path,
    author_reply_check,
    probe_result,
    read_test_author_settings,
    receive_author_reply,
)

MARKERS = FileMarkers(open="<<FILE {path}>>", end="<<END>>")


def settings(**changes: Any) -> AuthorSettings:
    base = AuthorSettings(
        enabled=True, write_globs=("Tests/Scenarios/{id}-*.json", "Docs/Reports/plan-{id}.md"), markers=MARKERS
    )
    return replace(base, **changes)


def block(path: str, body: str = "x") -> str:
    return f"<<FILE {path}>>\n{body}\n<<END>>\n"


def test_no_session_file_means_disabled_with_defaults(tmp_path: Path) -> None:
    out = read_test_author_settings(tmp_path / "session.json")
    assert (out.enabled, out.model, out.turns, out.skill, out.revisions, out.attempts) == (
        False,
        "opus",
        30,
        "testplan",
        1,
        3,
    )
    assert read_test_author_settings(tmp_path / "none.json", builder="sonnet").model == "sonnet"


def test_the_testauthor_object_enables_and_overrides(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    doc = {
        "testAuthor": {
            "model": "haiku",
            "turns": 12,
            "revisions": 0,
            "attempts": 5,
            "lock": "L-{id}",
            "writeGlobs": ["a/{id}.md"],
        },
        "fileMarkers": {"open": "<<FILE {path}>>", "end": "<<END>>"},
    }
    path.write_text(json.dumps(doc), encoding="utf-8")
    out = read_test_author_settings(path, builder="sonnet")
    assert (out.enabled, out.model, out.turns, out.revisions, out.attempts, out.lock) == (
        True,
        "haiku",
        12,
        0,
        5,
        "L-{id}",
    )
    assert out.write_globs == ("a/{id}.md",) and out.markers == MARKERS


def test_a_session_file_without_the_object_stays_disabled(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"fileMarkers": {"open": "<<FILE {path}>>", "end": "<<END>>"}}), encoding="utf-8")
    out = read_test_author_settings(path)
    assert out.enabled is False and out.markers == MARKERS
    path.write_text("not json", encoding="utf-8")
    assert read_test_author_settings(path).enabled is False


def test_start_arguments_allow_reading_only() -> None:
    args = author_args(settings(turns=9), ["--x"])
    assert args == [
        "--allowedTools",
        "Read,Grep,Glob,Skill",
        "--disallowedTools",
        "WebFetch,WebSearch",
        "--max-turns",
        "9",
        "--x",
    ]
    assert author_path("Docs/{id}.md", "225") == "Docs/225.md"


def test_a_reply_without_blocks_is_checked_first() -> None:
    out = author_reply_check("/r", "7", settings(), "just text")
    assert out.files == [] and out.why == ["no file block in the reply"]


def test_a_good_reply_has_no_problems() -> None:
    reply = block("Tests/Scenarios/7-jump.json", "{}") + block("Docs/Reports/plan-7.md", "| 1 | a |")
    out = author_reply_check("/r", "7", settings(), reply)
    assert out.why == [] and [f.path for f in out.files] == ["Tests/Scenarios/7-jump.json", "Docs/Reports/plan-7.md"]


def test_files_outside_the_globs_unterminated_and_empty_are_problems() -> None:
    reply = block("src/evil.py") + block("Docs/Reports/plan-7.md", "   ") + "<<FILE Tests/Scenarios/7-x.json>>\nopen"
    out = author_reply_check("/r", "7", settings(), reply)
    assert out.why == [
        "unterminated: Tests/Scenarios/7-x.json",
        "outside its files: src/evil.py",
        "empty: Docs/Reports/plan-7.md",
    ]


def test_a_first_problem_retries_a_second_stops(tmp_path: Path) -> None:
    first = receive_author_reply(tmp_path, "7", settings(), "nothing", 1)
    assert (first.action, first.line, first.files) == ("retry", "no file block in the reply", [])
    last = receive_author_reply(tmp_path, "7", settings(), "nothing", 2)
    assert (last.action, last.note) == ("stop", "test author failed: no file block in the reply")


def test_a_good_reply_is_written_by_the_watcher(tmp_path: Path) -> None:
    out = receive_author_reply(tmp_path, "7", settings(), block("Tests/Scenarios/7-jump.json", "{}"), 1)
    assert (out.action, out.files) == ("ok", ["Tests/Scenarios/7-jump.json"])
    assert (tmp_path / "Tests/Scenarios/7-jump.json").read_text(encoding="utf-8") == "{}\n"


def test_the_probe_line() -> None:
    reply = block("Tests/Scenarios/7-a.json") + block("Docs/Reports/plan-7.md")
    assert probe_result("/r", "7", settings(), reply) == "PROBE: OK Tests/Scenarios/7-a.json, Docs/Reports/plan-7.md"
    assert probe_result("/r", "7", settings(), "") == "PROBE: FAIL no file block in the reply"
