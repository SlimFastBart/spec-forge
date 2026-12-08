"""Completed marks: parse, format and append the owner's Mark completed / Back to Done lines."""

from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.completed_marks import add_completed_mark, format_completed_line, get_completed_marks

NOW = datetime(2026, 12, 4, 9, 5, 7)


def test_parse_keeps_the_latest_state_per_number() -> None:
    text = "216 COMPLETED 2026-12-01T10:00:00\r\n216 OPEN 2026-12-02T10:00:00\n217 COMPLETED x\nbad line\n218 done y\n"
    assert get_completed_marks(text) == {"216": "OPEN", "217": "COMPLETED"}


def test_parse_needs_three_digits_and_a_time_word() -> None:
    assert get_completed_marks("12 COMPLETED t\n1234 COMPLETED t\n216 COMPLETED\n216 COMPLETED a b\n") == {}


def test_format_line_uses_iso_seconds() -> None:
    assert format_completed_line("042", "COMPLETED", NOW) == "042 COMPLETED 2026-12-04T09:05:07"


@pytest.mark.parametrize(
    ("num", "state"), [("42", "COMPLETED"), ("042", "completed"), ("042", "DONE"), ("04a", "OPEN")]
)
def test_format_line_rejects_bad_input(num: str, state: str) -> None:
    with pytest.raises(ValueError, match="bad mark"):
        format_completed_line(num, state, NOW)


def test_add_writes_the_line_and_creates_the_folder(tmp_path: Path) -> None:
    reports = tmp_path / "Docs" / "Reports"
    assert add_completed_mark(reports, "042", "completed", NOW) == "042 COMPLETED 2026-12-04T09:05:07"
    assert (reports / "completed.txt").read_bytes() == b"042 COMPLETED 2026-12-04T09:05:07\n"


def test_add_twice_with_the_same_state_writes_once(tmp_path: Path) -> None:
    assert add_completed_mark(tmp_path, "042", "COMPLETED", NOW) != ""
    assert add_completed_mark(tmp_path, "042", "COMPLETED", NOW) == ""
    assert (tmp_path / "completed.txt").read_text().count("042") == 1


def test_add_a_changed_state_appends_and_other_numbers_are_independent(tmp_path: Path) -> None:
    add_completed_mark(tmp_path, "042", "COMPLETED", NOW)
    add_completed_mark(tmp_path, "043", "COMPLETED", NOW)
    assert add_completed_mark(tmp_path, "042", "OPEN", NOW) != ""
    marks = get_completed_marks((tmp_path / "completed.txt").read_text())
    assert marks == {"042": "OPEN", "043": "COMPLETED"}


def test_add_a_bad_number_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="bad mark"):
        add_completed_mark(tmp_path, "x", "COMPLETED", NOW)
    assert not (tmp_path / "completed.txt").exists()
