"""Port of tests/verdict.Tests.ps1 (DECISIONS 009): the same 13 cases."""

from spec_forge.verdicts import get_job_red_of, get_report_text_verdict, get_task_verdict


def test_green_when_all_machine_checks_pass_and_no_look_items() -> None:
    assert get_task_verdict(True, False) == "GREEN"


def test_needs_eyes_when_machine_checks_pass_but_a_human_must_look() -> None:
    assert get_task_verdict(True, True) == "NEEDS-EYES"


def test_needs_eyes_when_a_machine_check_failed_even_with_no_look_items() -> None:
    assert get_task_verdict(False, False) == "NEEDS-EYES"


def test_reads_the_verdict_line_of_a_report() -> None:
    assert get_report_text_verdict("# Report 001\nVerdict: GREEN\n") == "GREEN"


def test_needs_attention_counts_as_red() -> None:
    assert get_report_text_verdict("Verdict: NEEDS-ATTENTION\n") == "RED"


def test_no_verdict_line_gives_none() -> None:
    assert get_report_text_verdict("# Report 001\nno verdict here\n") is None


def test_verdict_after_the_first_ten_lines_is_ignored() -> None:
    text = "\n".join(f"line {n}" for n in range(1, 11)) + "\nVerdict: GREEN"
    assert get_report_text_verdict(text) is None


def test_windows_line_endings_are_accepted() -> None:
    assert get_report_text_verdict("# Report\r\nVerdict: RED\r\n") == "RED"


def test_job_is_red_when_builder_exited_non_zero_and_not_over_budget() -> None:
    assert get_job_red_of(1, False, "Verdict: GREEN") is True


def test_job_is_not_red_when_turn_budget_was_hit_but_report_says_green() -> None:
    assert get_job_red_of(1, True, "Verdict: GREEN") is False


def test_job_is_red_when_there_is_no_report() -> None:
    assert get_job_red_of(0, False, "") is True


def test_job_is_red_when_report_says_red_even_with_exit_zero() -> None:
    assert get_job_red_of(0, False, "Verdict: RED") is True


def test_job_is_not_red_when_exit_zero_and_report_says_green() -> None:
    assert get_job_red_of(0, False, "Verdict: GREEN") is False
