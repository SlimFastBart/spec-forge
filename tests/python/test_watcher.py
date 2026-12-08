"""Watcher slice 1: limit-hit detection in a run log, and the status line the dashboard reads."""

from datetime import datetime
from pathlib import Path

from spec_forge.watcher import limit_hit, write_status

RESULT_LIMIT = '{"type": "result", "is_error": true, "result": "Claude usage limit reached. Resets at 5pm"}'
RESULT_OK = '{"type": "result", "is_error": false, "result": "done"}'


def test_an_error_result_with_a_usage_limit_is_a_hit() -> None:
    assert limit_hit([RESULT_LIMIT])


def test_a_plain_text_line_about_the_limit_is_a_hit() -> None:
    assert limit_hit(["Usage limit reached for this account"])


def test_a_normal_result_is_not_a_hit() -> None:
    assert not limit_hit([RESULT_OK])


def test_a_json_line_that_only_mentions_resets_is_not_a_hit() -> None:
    assert not limit_hit(['{"type": "assistant", "text": "limit reached in the test plan"}'])


def test_only_the_last_fifteen_lines_are_read() -> None:
    lines = [RESULT_LIMIT] + [RESULT_OK] * 15
    assert not limit_hit(lines)
    assert limit_hit([RESULT_OK] * 14 + [RESULT_LIMIT])


def test_write_status_puts_a_timestamp_and_replaces_the_previous_line(tmp_path: Path) -> None:
    path = tmp_path / "agent_status.txt"
    write_status(path, "first", datetime(2026, 12, 3, 22, 30, 0))
    write_status(path, "RUNNING 012", datetime(2026, 12, 3, 22, 31, 5))
    assert path.read_text(encoding="utf-8") == "2026-12-03T22:31:05 RUNNING 012\n"
