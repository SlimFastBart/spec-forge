"""Coordinator: grants job slots per tick, from one limit sample and the lock files."""

from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.coordinator import Grant, grant_slots

NOW = datetime(2026, 12, 3, 22, 0, 0)
NOW_UNIX = int(NOW.timestamp())
FINE: dict[str, Any] = {"five": 10.0, "five_resets": None, "seven": 20.0, "seven_resets": None}


def run(tmp_path: Path, projects: list[str], slots: int = 2, sample: dict[str, Any] | None = FINE) -> list[Grant]:
    return grant_slots(
        projects,
        tmp_path / "locks",
        sample,
        max_five=90,
        max_week=95,
        slots=slots,
        now=NOW,
        pid=1,
        stale_after=3600,
    )


def test_two_projects_each_get_a_slot_when_there_is_room(tmp_path: Path) -> None:
    grants = run(tmp_path, ["alpha", "beta"], slots=2)
    assert [g.granted for g in grants] == [True, True]
    assert (tmp_path / "locks" / "alpha.lock").exists()
    assert (tmp_path / "locks" / "beta.lock").exists()


def test_a_project_that_is_already_running_is_not_started_again(tmp_path: Path) -> None:
    run(tmp_path, ["alpha"], slots=2)
    again = run(tmp_path, ["alpha"], slots=2)
    assert again[0].granted is False
    assert again[0].reason == "already running"


def test_no_free_slot_means_no_grant(tmp_path: Path) -> None:
    run(tmp_path, ["alpha"], slots=1)
    grants = run(tmp_path, ["beta"], slots=1)
    assert grants[0].granted is False
    assert grants[0].reason == "no free slot"


def test_a_blocking_sample_grants_nothing(tmp_path: Path) -> None:
    hot = {"five": 95.0, "five_resets": NOW_UNIX + 3600, "seven": 20.0, "seven_resets": None}
    grants = run(tmp_path, ["alpha", "beta"], sample=hot)
    assert [g.granted for g in grants] == [False, False]
    assert "limit 5h 95" in grants[0].reason
    assert not (tmp_path / "locks" / "alpha.lock").exists()


def test_a_stale_lock_from_a_crash_does_not_block_forever(tmp_path: Path) -> None:
    locks = tmp_path / "locks"
    locks.mkdir()
    (locks / "alpha.lock").write_text('{"project": "alpha", "pid": 9, "started": 0.0}', encoding="utf-8")
    grants = run(tmp_path, ["alpha"], slots=1)
    assert grants[0].granted is True
