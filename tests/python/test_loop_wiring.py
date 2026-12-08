"""The loop reads priorities fresh each tick and passes the Haiku predicate to the tick (DECISIONS 064)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.loop import WatcherSettings, run_loop

NOW = datetime(2026, 12, 3, 22, 0, 0)
WEEK_FULL: dict[str, Any] = {
    "five": 10.0,
    "five_resets": None,
    "seven": 97.0,
    "seven_resets": int(NOW.timestamp()) + 86400 * 3,
}


def make(inbox: Path, *names: str) -> None:
    inbox.mkdir(parents=True, exist_ok=True)
    for name in names:
        (inbox / f"{name}.run").write_text("", encoding="utf-8")


def drafts(inbox: Path, status: Path, **extra: Any) -> WatcherSettings:
    return WatcherSettings(
        inbox=inbox, lane="drafts", status_file=status, queue_order=[], priority={}, max_five=90, max_week=95, **extra
    )


def go(settings: WatcherSettings, sample: dict[str, Any] | None = None) -> list[str]:
    return run_loop(settings, lambda: sample, lambda: NOW, lambda job: 0, lambda s: None, 1, 30)


def test_priorities_are_read_fresh_and_decide_the_analysis_order(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make(inbox, "analyze-a10", "analyze-a11")
    started = go(drafts(inbox, status, read_priority=lambda: {"a10": 3, "a11": 0}))
    assert started == ["analyze-a11"]


def test_the_haiku_predicate_lets_a_cheap_analysis_through_the_week_block(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make(inbox, "analyze-a10")
    assert go(drafts(inbox, status), WEEK_FULL) == []
    started = go(drafts(inbox, status, haiku_analysis=lambda job: job == "analyze-a10"), WEEK_FULL)
    assert started == ["analyze-a10"]
