"""Watcher slice 4: what one tick decides (DECISIONS 026)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.tick import decide_tick

NOW = datetime(2026, 12, 3, 22, 0, 0)
NOW_UNIX = int(NOW.timestamp())
FINE: dict[str, Any] = {"five": 10.0, "five_resets": None, "seven": 20.0, "seven_resets": None}
HOT: dict[str, Any] = {"five": 95.0, "five_resets": NOW_UNIX + 3600, "seven": 20.0, "seven_resets": None}


def job_in(inbox: Path, name: str = "012.run") -> None:
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / name).write_text("", encoding="utf-8")


def tick(inbox: Path, sample: dict[str, Any] | None = FINE, late: bool = False) -> Any:
    return decide_tick(inbox, "builder", [], {}, sample, NOW, 90, 95, late_week_reset=late)


def test_a_pause_file_stops_the_tick_even_with_a_job_waiting(tmp_path: Path) -> None:
    job_in(tmp_path)
    (tmp_path / "PAUSE").write_text("", encoding="utf-8")
    assert tick(tmp_path).action == "paused"


def test_no_job_means_idle(tmp_path: Path) -> None:
    assert tick(tmp_path).action == "idle"


def test_a_job_with_room_in_the_limits_runs(tmp_path: Path) -> None:
    job_in(tmp_path)
    decision = tick(tmp_path)
    assert decision.action == "run"
    assert decision.job == "012"


def test_a_blocking_limit_waits(tmp_path: Path) -> None:
    job_in(tmp_path)
    decision = tick(tmp_path, sample=HOT)
    assert decision.action == "limit"
    assert "limit 5h 95" in decision.reason


def test_force_runs_the_job_past_the_limit(tmp_path: Path) -> None:
    job_in(tmp_path)
    (tmp_path / "FORCE").write_text("", encoding="utf-8")
    assert tick(tmp_path, sample=HOT).action == "run"


def test_the_late_week_rule_lets_a_job_run_at_95_only_when_on(tmp_path: Path) -> None:
    job_in(tmp_path)
    week95 = {"five": 10.0, "five_resets": None, "seven": 95.0, "seven_resets": NOW_UNIX + 6 * 3600}
    assert tick(tmp_path, sample=week95, late=False).action == "limit"
    assert tick(tmp_path, sample=week95, late=True).action == "run"
