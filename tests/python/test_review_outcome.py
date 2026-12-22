"""The review result, the outcome rule and the report section (DECISIONS 070).

Port of Get-ReviewResult, Get-ReviewFirstIssue, Get-ReviewOutcome, Add-ReviewToReport, Get-ReviewChip,
Get-FinalResultText, ConvertTo-ReviewText and Save-ReviewCapture (core/review_lib.ps1)."""

import json
from pathlib import Path

from spec_forge.review import (
    AuditRow,
    ReviewOutcome,
    add_review_to_report,
    final_result_text,
    review_chip,
    review_first_issue,
    review_outcome,
    review_result,
    review_text_from_final,
    save_review_capture,
)

HARD = AuditRow("hard", "scope", "x.cs changed outside the spec's scope")


def test_result_reads_the_first_line_only() -> None:
    assert review_result("Review: PASS\nok") == "PASS"
    assert review_result("﻿\n\nReview: FAIL\n- bad") == "FAIL"
    assert review_result("Looks fine\nReview: PASS") == "missing"
    assert review_result("") == "missing"


def test_first_issue_is_the_first_bullet_after_the_verdict() -> None:
    assert review_first_issue("Review: FAIL\n\nintro\n- **Bad** thing\n- second") == "Bad thing"
    assert review_first_issue("Review: FAIL\n1. numbered one") == "numbered one"
    assert review_first_issue("Review: FAIL\nno bullets") == ""
    assert review_first_issue("- not skipped?\n") == ""


def test_green_with_a_pass_and_no_hard_row_stays_green() -> None:
    out = review_outcome("010", "GREEN", [], "Review: PASS\n", "run")
    assert out == ReviewOutcome("GREEN", "PASS", "Reports/010.md; review PASS", [])


def test_a_hard_row_or_a_fail_makes_green_review_fail() -> None:
    hard = review_outcome("010", "GREEN", [HARD], "Review: PASS\n", "run")
    assert (hard.verdict, hard.review) == ("REVIEW-FAIL", "FAIL")
    assert hard.note == "review FAIL: x.cs changed outside the spec's scope"
    failed = review_outcome("010", "GREEN", [], "Review: FAIL\n- it breaks", "run")
    assert failed.issues == ["review: it breaks"] and failed.verdict == "REVIEW-FAIL"
    assert review_outcome("010", "GREEN", [], "Review: FAIL\n", "run").issues == ["review: FAIL (no issue line)"]


def test_needs_eyes_and_red_are_kept_and_none_never_fails() -> None:
    assert review_outcome("010", "NEEDS-EYES", [HARD], "Review: PASS", "run").verdict == "NEEDS-EYES"
    none = review_outcome("010", "RED", [HARD], "", "none")
    assert (none.verdict, none.review, none.note) == ("RED", "off", "Reports/010.md; review off")


def test_off_skipped_and_missing_never_fail() -> None:
    assert review_outcome("010", "GREEN", [], "", "skip").note == "Reports/010.md; review skipped: limits"
    assert review_outcome("010", "GREEN", [], "", "off").review == "off"
    assert review_outcome("010", "GREEN", [], "no verdict line", "run").review == "missing"


def test_the_review_section_goes_before_stats_and_replaces_an_old_one() -> None:
    outcome = ReviewOutcome("REVIEW-FAIL", "FAIL", "n", ["review: it breaks"])
    report = "# R\n\nVerdict: GREEN\n\nStats: 1 file\n"
    out = add_review_to_report(report, outcome, [])
    assert out == "# R\n\nVerdict: GREEN\n\n## Review\nReview: FAIL\n- review: it breaks\n\nStats: 1 file\n"
    again = add_review_to_report(out, ReviewOutcome("GREEN", "PASS", "n", []), [])
    assert again.count("## Review") == 1 and "Review: PASS" in again and "it breaks" not in again


def test_the_section_for_skipped_off_and_no_stats() -> None:
    skipped = add_review_to_report("# R\n", ReviewOutcome("GREEN", "skipped", "n", []), [HARD])
    assert "review skipped: limits" in skipped and "| Level | Kind | Finding | Why |" in skipped
    assert add_review_to_report("# R", ReviewOutcome("GREEN", "off", "n", []), []).endswith(
        "Review: off (not reviewed)\n\n"
    )


def test_the_chip_comes_from_the_row_note() -> None:
    assert review_chip("Reports/010.md; review PASS") == "PASS"
    assert review_chip("review skipped: limits") == "skipped"
    assert review_chip("plain note") == ""


def test_final_result_text_is_the_last_result_event() -> None:
    lines = [
        json.dumps({"type": "assistant", "result": "no"}),
        json.dumps({"type": "result", "result": "first"}),
        'not json with "result"',
        json.dumps({"type": "result", "result": "Review: PASS\nbody"}),
    ]
    assert final_result_text(lines) == "Review: PASS\nbody"
    assert final_result_text(["{}"]) == ""


def test_review_text_from_the_final_message() -> None:
    assert review_text_from_final("\n**Review: PASS**\nbody\n\n") == "Review: PASS\nbody\n"
    assert review_text_from_final("Here is my review\n\nReview: FAIL\n- bad") == "Review: FAIL\n- bad\n"
    assert review_text_from_final("Here is my review\n**Review: PASS**\nbody") == "Review: PASS\nbody\n"
    assert review_text_from_final("I would say Review: PASS here") == ""
    assert review_text_from_final("Intro\nReview: PASS\nReview: FAIL") == ""
    assert review_text_from_final("") == ""


def test_the_capture_writes_the_report_file_or_nothing(tmp_path: Path) -> None:
    assert save_review_capture(tmp_path, "010", "Review: FAIL\n- bad") == "Review: FAIL\n- bad\n"
    assert (tmp_path / "review-010.md").read_text(encoding="utf-8") == "Review: FAIL\n- bad\n"
    assert save_review_capture(tmp_path, "011", "no verdict") == ""
    assert not (tmp_path / "review-011.md").exists()
