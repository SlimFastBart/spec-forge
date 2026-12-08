"""Late-week rule: near the weekly reset, the weekly threshold may rise to 99 (DECISIONS 022)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.coordinator import grant_slots
from spec_forge.limit_guard import check_limit_guard, week_limit_for_tick

NOW = datetime(2026, 12, 3, 22, 0, 0)
NOW_UNIX = int(NOW.timestamp())
HOUR = 3600


def sample(five: float, seven: float, seven_resets: int | None) -> dict[str, Any]:
    return {"five": five, "five_resets": None, "seven": seven, "seven_resets": seven_resets}


def test_the_rule_is_off_by_default() -> None:
    assert week_limit_for_tick(sample(10.0, 95.0, NOW_UNIX + 6 * HOUR), NOW, 90, 95) == 95


def test_the_threshold_rises_to_99_when_the_reset_is_within_12_hours() -> None:
    limit = week_limit_for_tick(sample(10.0, 95.0, NOW_UNIX + 6 * HOUR), NOW, 90, 95, enabled=True)
    assert limit == 99


def test_a_reset_more_than_12_hours_away_keeps_the_normal_threshold() -> None:
    assert week_limit_for_tick(sample(10.0, 95.0, NOW_UNIX + 13 * HOUR), NOW, 90, 95, enabled=True) == 95


def test_a_busy_five_hour_window_keeps_the_normal_threshold() -> None:
    assert week_limit_for_tick(sample(90.0, 95.0, NOW_UNIX + 6 * HOUR), NOW, 90, 95, enabled=True) == 95


def test_an_unknown_or_past_reset_keeps_the_normal_threshold() -> None:
    assert week_limit_for_tick(sample(10.0, 95.0, None), NOW, 90, 95, enabled=True) == 95
    assert week_limit_for_tick(sample(10.0, 95.0, NOW_UNIX - 60), NOW, 90, 95, enabled=True) == 95


def test_above_99_the_guard_still_blocks() -> None:
    limit = week_limit_for_tick(sample(10.0, 99.5, NOW_UNIX + 6 * HOUR), NOW, 90, 95, enabled=True)
    result = check_limit_guard(sample(10.0, 99.5, NOW_UNIX + 6 * HOUR), False, 90, limit, NOW)
    assert result.block


def test_the_coordinator_grants_at_95_only_when_the_rule_is_on(tmp_path: Path) -> None:
    week95 = sample(10.0, 95.0, NOW_UNIX + 6 * HOUR)
    off = grant_slots(["alpha"], tmp_path / "off", week95, 90, 95, 1, NOW, 1, 3600)
    on = grant_slots(["alpha"], tmp_path / "on", week95, 90, 95, 1, NOW, 1, 3600, late_week_reset=True)
    assert off[0].granted is False
    assert on[0].granted is True
