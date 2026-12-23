"""The round of answers after the review (DECISIONS 151): findings to the author, tests, second review, report."""

import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from test_pipeline import agents, builder, config, git, project

from spec_forge.answer_round import (
    AnswerSettings,
    Finding,
    put_in_report,
    read_answer_settings,
    read_answers,
    read_findings,
)
from spec_forge.pipeline import Pipeline, PipelineConfig
from spec_forge.review import ReviewSettings, review_audit

A = {"file": "src/dmg.py", "line": 2, "severity": "note", "claim": "negative damage heals", "evidence": "x - armor"}
B = {"file": "src/dmg.py", "line": None, "severity": "block", "claim": "armor is not checked", "evidence": "line 1"}


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)


def review(verdict: str, *findings: Mapping[str, object]) -> str:
    return f"Review: {verdict}\n- prose\n\n```json\n{json.dumps({'findings': findings})}\n```\n"


def said(*actions: str) -> str:
    rows = [{"finding": n, "action": action, "reason": f"because {n}"} for n, action in enumerate(actions, 1)]
    return json.dumps({"answers": rows})


class Sessions:
    """A fake claude: gives the replies in turn, edits the code in an author session, keeps every prompt."""

    def __init__(self, root: Path, *replies: str) -> None:
        self.root, self.replies, self.kinds = root, list(replies), list[str]()
        self.argv = list[list[str]]()

    def __call__(self, argv: Sequence[str], log: Path) -> int:
        author = "answer-brief" in argv[1]
        self.kinds.append("author" if author else "review")
        self.argv.append(list(argv))
        if author:
            (self.root / "src/dmg.py").write_text(f"def hit(x, armor=0):\n    return max(0, x - armor)  # {log.name}\n")
        log.write_text(json.dumps({"type": "result", "result": self.replies.pop(0)}) + "\n", encoding="utf-8")
        return 0


def run(root: Path, sessions: Sessions, *verify: str, **changes: object) -> tuple[str, str]:
    texts = [*verify] or ["BUILD: PASS\n"]
    cfg = replace(
        config(root, sessions, verifier=False),
        answers=AnswerSettings(True, 33),
        builder_model="sonnet",
        allowed_tools=("Bash(pytest:*)",),
        verify=lambda job: texts.pop(0) if len(texts) > 1 else texts[0],
        commit_answers=lambda job: commit_all(root),
    )
    pipe = Pipeline(builder(root), replace(cfg, **changes))  # type: ignore[arg-type]
    pipe.start("001")
    return pipe.outcome("001"), (root / "Docs/Reports/001.md").read_text(encoding="utf-8")


def commit_all(root: Path) -> None:
    git(root, "add", "-A")
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "answers"], check=False)


def test_a_note_of_a_passing_review_goes_to_the_author_and_a_second_review(tmp_path: Path) -> None:
    root = project(tmp_path)
    sessions = Sessions(root, review("PASS", A), said("fixed"), review("PASS"))
    outcome, report = run(root, sessions)
    assert sessions.kinds == ["review", "author", "review"] and outcome == "green"
    assert "- 1. fixed, note, src/dmg.py:2: negative damage heals Answer: because 1" in report
    assert "For a person" not in report and "answers " in report.split("Timing:")[1].split("\n")[0]
    assert report.index("## Answers to the review") < report.index("## Review") < report.index("Stats:")
    assert "answers" in git(root, "log", "--format=%s")
    brief = (root / "Docs/Reports/answer-brief-001-1.md").read_text(encoding="utf-8")
    assert "negative damage heals" in brief and "damage is reduced by armor" in brief and "git diff " in brief
    argv = sessions.argv[1]
    assert argv[argv.index("--max-turns") + 1] == "33" and argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert argv[argv.index("--allowedTools") + 1] == "Bash(pytest:*)"
    second = (root / "Docs/Reports/review-brief-001-2.md").read_text(encoding="utf-8")
    assert "second review" in second and "because 1" in second and '"findings"' in second
    assert (root / "Docs/Reports/review-001.md").read_text(encoding="utf-8").count("negative damage") == 1


def test_a_failed_review_can_be_repaired(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome, report = run(root, Sessions(root, review("FAIL", B), said("fixed"), review("PASS")))
    assert outcome == "green" and "## Review\nReview: PASS" in report and report.count("## Review\n") == 1


def test_a_second_review_that_fails_keeps_the_job_red(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome, report = run(root, Sessions(root, review("FAIL", B), said("rejected"), review("FAIL", B)))
    assert outcome == "red" and "- second review, block: src/dmg.py: armor is not checked" in report


def test_a_blocked_finding_needs_eyes_and_stands_at_the_top(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome, report = run(root, Sessions(root, review("PASS", A, A), said("fixed", "blocked"), review("PASS")))
    head = report.split("| 1 |")[0]
    assert outcome == "needs-eyes" and "Verdict: NEEDS-EYES" in head
    assert "**For a person before the merge (1):**\n- blocked: src/dmg.py:2: negative damage heals" in head


def test_the_verifier_does_not_lift_needs_eyes(tmp_path: Path) -> None:
    root = project(tmp_path)
    proof = "<<<FILE Docs/Reports/verify-001.md>>>\n- C1 (visible): Proof: visual\n<<<END>>>\n"
    sessions = Sessions(root, review("PASS", A), said("blocked"), review("PASS"), proof)
    outcome, _ = run(root, sessions, verifier=config(root, sessions).verifier)
    assert outcome == "needs-eyes"


def test_a_finding_without_an_answer_needs_eyes(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome, report = run(root, Sessions(root, review("PASS", A), "I am done.", review("PASS")))
    assert outcome == "needs-eyes" and "- no answer: src/dmg.py:2" in report


def test_a_note_of_the_second_review_is_shown_but_keeps_green(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome, report = run(root, Sessions(root, review("PASS", A), said("fixed"), review("PASS", A)))
    assert outcome == "green" and "- second review, note: src/dmg.py:2" in report.split("| 1 |")[0]


def test_failed_tests_go_back_to_the_author_once(tmp_path: Path) -> None:
    root = project(tmp_path)
    sessions = Sessions(root, review("PASS", A), said("fixed"), said("fixed"), review("PASS"))
    outcome, _ = run(root, sessions, "BUILD: PASS\n", "boom 42\nBUILD: FAIL\n", "BUILD: PASS\n")
    assert outcome == "green" and sessions.kinds == ["review", "author", "author", "review"]
    brief = (root / "Docs/Reports/answer-brief-001-2.md").read_text(encoding="utf-8")
    assert "boom 42" in brief and "because 1" in brief


def test_tests_that_stay_broken_end_red_without_a_second_review(tmp_path: Path) -> None:
    root = project(tmp_path)
    sessions = Sessions(root, review("PASS", A), said("fixed"), said("fixed"))
    outcome, report = run(root, sessions, "BUILD: PASS\n", "BUILD: FAIL\n", "BUILD: FAIL\n")
    assert outcome == "red" and sessions.kinds == ["review", "author", "author"]
    assert "Verdict: RED" in report and "The tests fail after the answers" in report


def test_a_review_without_a_list_is_not_passed_in_silence(tmp_path: Path) -> None:
    root = project(tmp_path)
    sessions = Sessions(root, "Review: PASS\n- negative damage heals\n")
    outcome, report = run(root, sessions)
    assert outcome == "needs-eyes" and sessions.kinds == ["review"] and "no readable list" in report


def test_a_second_review_without_a_list_needs_eyes(tmp_path: Path) -> None:
    root = project(tmp_path)
    outcome, report = run(root, Sessions(root, review("PASS", A), said("fixed"), "no verdict"))
    assert outcome == "needs-eyes" and "review-001-2.md" in report


def test_no_findings_and_failing_tests_start_no_author(tmp_path: Path) -> None:
    root = project(tmp_path)
    clean = Sessions(root, review("PASS"))
    assert run(root, clean)[0] == "green" and clean.kinds == ["review"]
    broken = Sessions(root, review("PASS", A))
    outcome, report = run(root, broken, "BUILD: FAIL\n")
    assert outcome == "needs-eyes" and broken.kinds == ["review"] and "- 1. not sent, note" in report


def test_without_the_setting_nothing_changes(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[str] = []
    pipe = Pipeline(builder(root), config(root, agents(review("PASS", A), "", calls), verifier=False))
    pipe.start("001")
    assert pipe.outcome("001") == "green" and calls == ["review"]
    assert "List of findings" not in (root / "Docs/Reports/review-brief-001.md").read_text(encoding="utf-8")
    assert "Answers to the review" not in (root / "Docs/Reports/001.md").read_text(encoding="utf-8")
    assert PipelineConfig.answers == AnswerSettings()


def test_settings(tmp_path: Path) -> None:
    file = tmp_path / "s.json"
    assert read_answer_settings(file) == AnswerSettings()
    for text, wanted in (
        ("{", AnswerSettings()),
        ('{"review": {}}', AnswerSettings()),
        ('{"answers": {}}', AnswerSettings(True, 40)),
        ('{"answers": {"turns": 12}}', AnswerSettings(True, 12)),
    ):
        file.write_text(text)
        assert read_answer_settings(file) == wanted


def test_reading_findings_and_answers() -> None:
    assert read_findings(review("PASS", A)) == (Finding("src/dmg.py", 2, "note", "negative damage heals", "x - armor"),)
    assert read_findings("Review: PASS\nuse {x}") is None
    assert read_findings(review("PASS", A, {**B, "severity": "high"})) is None
    assert set(read_answers("Done.\n" + said("fixed", "maybe", "blocked", "fixed"), 3)) == {1, 3}
    twice = json.dumps({"answers": [{"finding": 1, "action": a, "reason": ""} for a in ("fixed", "blocked")]})
    assert read_answers(twice, 1) == {}


def test_a_rerun_replaces_the_old_parts_of_the_report() -> None:
    text = "# R\nVerdict: GREEN\nTiming: build 1s\n\n| 1 | a | b |\n\n## Review\nReview: PASS\n\nStats: 1\n"
    once = put_in_report(text, "NEEDS-EYES", ["first"], ["1. blocked"])
    again = put_in_report(once, "NEEDS-EYES", ["second"], ["1. fixed"])
    assert "first" not in again and "blocked" not in again and again.count("For a person") == 1
    assert put_in_report(again, "GREEN", [], []).replace("NEEDS-EYES", "GREEN") == text


def test_the_files_of_the_round_are_no_scope_finding() -> None:
    own = [f"docs/Reports/{name}.md" for name in ("review-001", "review-brief-001-2", "answer-brief-001-1")]
    other = "docs/Reports/review-002.md"
    rows = review_audit("# Task 001\n\n## Scope\nsrc/a.py\n", "", [*own, other], "", "", ReviewSettings(), added=own)
    assert [row.text for row in rows if row.kind == "scope"] == [f"{other} changed outside the spec's scope"]
