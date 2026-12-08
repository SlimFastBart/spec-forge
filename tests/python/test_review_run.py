"""One review step after a job (DECISIONS 104): audit, brief, reviewer, saved review, verdict, report section."""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from spec_forge.review import ReviewSettings
from spec_forge.review_run import RunAgent, run_review
from spec_forge.test_author import AuthorSettings

SPEC = (
    "# Task 001: damage\nStatus: todo\n\n## Scope\nsrc/dmg.py\n\n"
    "## Acceptance criteria\n1. damage is reduced by armor\n"
)
REPORT = "# Report 001\nVerdict: GREEN\n\n| 1 | damage is reduced by armor | done |\n\nStats: 1 turn\n"


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


def project(tmp_path: Path, report: str = REPORT) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "Docs/Tasks").mkdir(parents=True)
    (tmp_path / "Docs/Reports").mkdir(parents=True)
    (tmp_path / "Docs/Tasks/001-damage.md").write_text(SPEC)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/dmg.py").write_text("def hit(x):\n    return x\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    base = git(tmp_path, "rev-parse", "HEAD")
    (tmp_path / "Docs/Reports/jobbase-001.txt").write_text(base + "\n")
    (tmp_path / "src/dmg.py").write_text("def hit(x, armor=0):\n    return x - armor\n")
    (tmp_path / "Docs/Reports/001.md").write_text(report)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "job 001")
    return tmp_path


def fake_agent(reply: str, calls: list[list[str]]) -> RunAgent:
    def run(argv: Sequence[str], log: Path) -> int:
        calls.append(list(argv))
        event = {"type": "result", "result": reply}
        log.write_text(json.dumps(event) + "\n", encoding="utf-8")
        return 0

    return run


SETTINGS = ReviewSettings(enabled=True, model="sonnet", turns=7)


def test_a_passing_review_keeps_green_and_is_saved_and_added_to_the_report(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    outcome = run_review(root, "001", SETTINGS, AuthorSettings(), fake_agent("Review: PASS\n- fine\n", calls), five=10)
    assert outcome.verdict == "GREEN" and outcome.review == "PASS"
    assert (root / "Docs/Reports/review-001.md").read_text() == "Review: PASS\n- fine\n"
    assert (
        "Review task 001" in (root / "Docs/Reports/review-brief-001.md").read_text()
        or "task 001" in (root / "Docs/Reports/review-brief-001.md").read_text()
    )
    report = (root / "Docs/Reports/001.md").read_text()
    assert "## Review\nReview: PASS" in report and report.index("## Review") < report.index("Stats:")
    argv = calls[0]
    assert argv[argv.index("--model") + 1] == "sonnet" and argv[argv.index("--max-turns") + 1] == "7"
    assert "Edit,NotebookEdit,WebFetch,WebSearch" in argv


def test_a_failing_review_turns_green_into_review_fail(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome = run_review(
        root, "001", SETTINGS, AuthorSettings(), fake_agent("Review: FAIL\n- armor ignored\n", []), five=10
    )
    assert outcome.verdict == "REVIEW-FAIL" and outcome.review == "FAIL"
    assert outcome.note == "review FAIL: review: armor ignored"


def test_no_review_when_off_when_red_or_when_the_limit_is_high(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    agent = fake_agent("Review: PASS\n", calls)
    assert run_review(root, "001", ReviewSettings(), AuthorSettings(), agent, five=10).review == "off"
    assert run_review(root, "001", SETTINGS, AuthorSettings(), agent, five=95).review == "skipped"
    assert calls == []
    red = tmp_path / "Docs/Reports/001.md"
    red.write_text(REPORT.replace("GREEN", "RED"))
    gone = run_review(root, "001", SETTINGS, AuthorSettings(), agent, five=10)
    assert gone.verdict == "RED" and calls == []


def test_a_reply_without_a_verdict_line_leaves_the_review_missing(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome = run_review(root, "001", SETTINGS, AuthorSettings(), fake_agent("looks fine to me", []), five=10)
    assert outcome.review == "missing" and outcome.verdict == "GREEN"
    assert not (root / "Docs/Reports/review-001.md").exists()
