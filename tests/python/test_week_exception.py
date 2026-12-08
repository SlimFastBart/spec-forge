"""Drafts lane: cheap Haiku analyses run through the weekly limit block (DECISIONS 062).

Port of the drafts-lane week exception in core/agent.ps1 (Test-WeekBlockIgnorable, dispatch_lib.ps1)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.tick import decide_tick

NOW = datetime(2026, 12, 3, 22, 0, 0)
NOW_UNIX = int(NOW.timestamp())
WEEK_FULL: dict[str, Any] = {"five": 10.0, "five_resets": None, "seven": 97.0, "seven_resets": NOW_UNIX + 86400 * 3}
FIVE_FULL: dict[str, Any] = {"five": 95.0, "five_resets": NOW_UNIX + 3600, "seven": 20.0, "seven_resets": None}


def jobs(inbox: Path, *names: str) -> None:
    inbox.mkdir(parents=True, exist_ok=True)
    for name in names:
        (inbox / f"{name}.run").write_text("", encoding="utf-8")


def haiku_a10(job: str) -> bool:
    return job == "analyze-a10"


def drafts_tick(inbox: Path, sample: dict[str, Any], haiku: Any = haiku_a10, lane: str = "drafts") -> Any:
    return decide_tick(
        inbox, lane, [], {}, sample, NOW, 90, 95, late_week_reset=False, blocked=lambda job: [], haiku_analysis=haiku
    )


def test_a_haiku_analysis_runs_through_the_week_block(tmp_path: Path) -> None:
    jobs(tmp_path, "analyze-a10", "approve-a11")
    decision = drafts_tick(tmp_path, WEEK_FULL)
    assert decision.action == "run"
    assert decision.job == "analyze-a10"


def test_without_a_haiku_analysis_the_week_block_holds(tmp_path: Path) -> None:
    jobs(tmp_path, "analyze-a11")
    decision = drafts_tick(tmp_path, WEEK_FULL)
    assert decision.action == "limit"


def test_the_builder_lane_never_gets_the_exception(tmp_path: Path) -> None:
    jobs(tmp_path, "012", "analyze-a10")
    assert drafts_tick(tmp_path, WEEK_FULL, lane="builder").action == "limit"


def test_the_five_hour_window_always_blocks(tmp_path: Path) -> None:
    jobs(tmp_path, "analyze-a10")
    assert drafts_tick(tmp_path, FIVE_FULL).action == "limit"


def test_without_a_haiku_predicate_nothing_changes(tmp_path: Path) -> None:
    jobs(tmp_path, "analyze-a10")
    decision = decide_tick(tmp_path, "drafts", [], {}, WEEK_FULL, NOW, 90, 95, blocked=lambda job: [])
    assert decision.action == "limit"
