"""Limit samples from `rate_limit_event` lines of the run logs (DECISIONS 114)."""

import json
import os
from pathlib import Path

from spec_forge.limit_samples import latest_limit, limit_samples, log_latest_limit

NOW = 1_800_000_000


def event(
    five: float | None = None,
    seven: float | None = None,
    five_resets: int = NOW + 3600,
    seven_resets: int = NOW + 86400,
) -> str:
    info: dict[str, dict[str, float | int]] = {}
    if five is not None:
        info["five_hour"] = {"utilization": five, "resetsAt": five_resets}
    if seven is not None:
        info["seven_day"] = {"utilization": seven, "resetsAt": seven_resets}
    return json.dumps({"type": "rate_limit_event", "rate_limit_info": info})


def write_log(path: Path, *lines: str, age: int = 0) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    stamp = NOW - age
    os.utime(path, (stamp, stamp))
    return path


def test_both_windows_become_percent_points_with_their_resets() -> None:
    samples = limit_samples(["noise", event(0.92, 0.404), '{"type": "result"}'])
    assert samples == [{"five": 92, "seven": 40, "five_resets": NOW + 3600, "seven_resets": NOW + 86400}]


def test_a_window_missing_from_an_event_stays_none_and_an_empty_event_is_dropped() -> None:
    assert limit_samples([event(0.5)]) == [{"five": 50, "seven": None, "five_resets": NOW + 3600, "seven_resets": None}]
    assert limit_samples([event()]) == []


def test_the_newest_value_of_each_window_wins_within_a_log(tmp_path: Path) -> None:
    log = write_log(tmp_path / "run-001.log", event(0.2, 0.1), event(0.6), event(None, 0.3))
    assert log_latest_limit(log) == {"five": 60, "five_resets": NOW + 3600, "seven": 30, "seven_resets": NOW + 86400}
    assert log_latest_limit(tmp_path / "missing.log") is None
    assert log_latest_limit(write_log(tmp_path / "run-002.log", "no events here")) is None


def test_the_newest_log_with_an_event_decides_and_all_session_logs_count(tmp_path: Path) -> None:
    write_log(tmp_path / "run-001.log", event(0.9, 0.9), age=500)
    write_log(tmp_path / "review-run-001.log", event(0.3, 0.2), age=10)
    write_log(tmp_path / "other.log", event(0.99, 0.99), age=1)
    got = latest_limit(tmp_path, NOW)
    assert got is not None and (got["five"], got["seven"]) == (30, 20)


def test_a_window_that_has_reset_is_dropped_and_no_logs_mean_none(tmp_path: Path) -> None:
    write_log(tmp_path / "run-001.log", event(0.95, 0.5, five_resets=NOW - 5))
    got = latest_limit(tmp_path, NOW)
    assert got is not None and got["five"] is None and got["five_resets"] is None and got["seven"] == 50
    write_log(tmp_path / "run-001.log", event(0.95, five_resets=NOW - 5))
    assert latest_limit(tmp_path, NOW) is None
    assert latest_limit(tmp_path / "nope", NOW) is None


def test_a_real_claude_rate_limit_event_is_read() -> None:
    """The line is copied from `claude -p ... --output-format stream-json --verbose` (Claude Code 2.1.336, 2026-12-04):
    the windows sit under rate_limit_info.unifiedWindows."""
    from pathlib import Path

    log = Path(__file__).parent / "fixtures" / "real_rate_limit_event.jsonl"
    got = log_latest_limit(log)
    assert got is not None
    assert got["five"] == 9 and got["seven"] == 7
    assert got["five_resets"] == 1796409600 and got["seven_resets"] == 1796979600
