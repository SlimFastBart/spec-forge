"""Port of tests/limit_guard.Tests.ps1 (DECISIONS 009): the same 11 cases.

Fixed clock: 2026-12-03 12:00 local time. Thresholds: 90 % five-hour window, 95 % week (as in agent.ps1).
"""

from datetime import datetime, timedelta
from typing import Any

from spec_forge.limit_guard import check_limit_guard, format_reset_time

NOW = datetime(2026, 12, 3, 12, 0, 0)
FUTURE = int((NOW + timedelta(hours=1)).timestamp())
PAST = int((NOW - timedelta(hours=1)).timestamp())


def new_sample(five: int, seven: int, five_resets: int = FUTURE, seven_resets: int = FUTURE) -> dict[str, Any]:
    return {"five": five, "five_resets": five_resets, "seven": seven, "seven_resets": seven_resets}


def guard(sample: dict[str, Any] | None, force: bool = False, **kwargs: Any) -> Any:
    return check_limit_guard(sample, force, 90, 95, NOW, **kwargs)


def test_no_sample_at_all_lets_a_job_start() -> None:
    assert guard(None).block is False


def test_both_windows_below_threshold_let_a_job_start() -> None:
    result = guard(new_sample(50, 20))
    assert result.block is False
    assert result.reason == ""


def test_window_whose_reset_has_passed_is_ignored() -> None:
    # A 95 % reading from an expired window says nothing about the current one.
    assert guard(new_sample(95, 10, five_resets=PAST)).block is False


def test_five_hour_window_at_threshold_blocks() -> None:
    result = guard(new_sample(90, 10))
    assert result.block is True
    assert "limit 5h 90%" in result.reason


def test_week_window_at_threshold_blocks() -> None:
    result = guard(new_sample(10, 95))
    assert result.block is True
    assert "limit week 95%" in result.reason


def test_until_is_the_later_reset_when_both_windows_are_over() -> None:
    later = FUTURE + 3600
    result = guard(new_sample(92, 96, five_resets=FUTURE, seven_resets=later))
    assert result.until == datetime.fromtimestamp(later)


def test_forced_start_goes_ahead_and_says_so() -> None:
    result = guard(new_sample(99, 99), force=True)
    assert result.block is False
    assert result.forced is True


def test_stale_sample_asks_for_a_probe_instead_of_blocking() -> None:
    result = guard(new_sample(95, 10), sample_at=NOW - timedelta(minutes=15))
    assert result.probe is True
    assert result.block is False


def test_stale_sample_blocks_once_the_probe_was_tried() -> None:
    # One probe per sample. If it did not refresh the reading, hold the queue.
    result = guard(new_sample(95, 10), sample_at=NOW - timedelta(minutes=15), probe_tried=True)
    assert result.block is True
    assert result.probe is False


def test_sample_written_before_the_watcher_started_counts_as_stale() -> None:
    result = guard(
        new_sample(95, 10),
        sample_at=NOW - timedelta(minutes=2),
        watcher_start=NOW - timedelta(minutes=1),
    )
    assert result.probe is True


def test_fresh_sample_taken_after_the_watcher_started_blocks() -> None:
    result = guard(
        new_sample(95, 10),
        sample_at=NOW - timedelta(minutes=2),
        watcher_start=NOW - timedelta(minutes=30),
    )
    assert result.block is True


def test_reset_time_formats_with_and_without_day() -> None:
    assert format_reset_time(None, False) == "?"
    assert format_reset_time(int(datetime(2026, 12, 3, 9, 5).timestamp()), False) == "09:05"
    assert format_reset_time(int(datetime(2026, 12, 3, 9, 5).timestamp()), True) == "Thu 09:05"
