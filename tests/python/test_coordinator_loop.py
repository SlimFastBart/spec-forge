"""The coordinator loop (DECISIONS 121): ticks over several projects, one limit sample, parallel job runs."""

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.coordinator_loop import ProjectRun, run_coordinator

NOW = datetime(2026, 12, 4, 15, 0, 0)
FINE: dict[str, Any] = {"five": 10.0, "five_resets": None, "seven": 20.0, "seven_resets": None}
HOT: dict[str, Any] = {"five": 95.0, "five_resets": None, "seven": 20.0, "seven_resets": None}


def project(name: str, jobs: list[str], seen: list[str] | None = None) -> ProjectRun:
    def run_tick() -> list[str]:
        job = jobs.pop(0)
        if seen is not None:
            seen.append(f"{name}:{job}")
        return [job]

    return ProjectRun(name, lambda: bool(jobs), run_tick)


def go(
    tmp_path: Path, projects: list[ProjectRun], sample: dict[str, Any] | None = FINE, slots: int = 2, ticks: int = 1
) -> list[tuple[str, str]]:
    return run_coordinator(
        projects, tmp_path / "locks", lambda: sample, lambda: NOW, lambda _: None, ticks, 0,
        slots=slots, max_five=90, max_week=95, pid=1, stale_after=3600,
    )  # fmt: skip


def test_two_projects_run_at_the_same_time(tmp_path: Path) -> None:
    barrier = threading.Barrier(2, timeout=5)

    def waiting(name: str) -> ProjectRun:
        def run_tick() -> list[str]:
            barrier.wait()  # only passes when both ticks run together
            return [name]

        return ProjectRun(name, lambda: True, run_tick)

    started = go(tmp_path, [waiting("a"), waiting("b")])
    assert sorted(started) == [("a", "a"), ("b", "b")]


def test_one_slot_means_one_project_per_tick_and_the_lock_is_released(tmp_path: Path) -> None:
    seen: list[str] = []
    projects = [project("a", ["1", "2"], seen), project("b", ["3"], seen)]
    go(tmp_path, projects, slots=1, ticks=1)
    assert seen == ["a:1"]
    assert not list((tmp_path / "locks").glob("*.lock"))
    go(tmp_path, projects, slots=1, ticks=2)
    assert seen == ["a:1", "a:2", "b:3"]


def test_a_hot_limit_sample_starts_nothing(tmp_path: Path) -> None:
    seen: list[str] = []
    assert go(tmp_path, [project("a", ["1"], seen)], sample=HOT) == []
    assert seen == []


def test_a_project_without_work_takes_no_slot(tmp_path: Path) -> None:
    seen: list[str] = []
    started = go(tmp_path, [project("idle", []), project("busy", ["7"], seen)], slots=1)
    assert started == [("busy", "7")]


def test_a_failing_project_does_not_stop_the_other_and_frees_its_lock(tmp_path: Path) -> None:
    def boom() -> list[str]:
        raise RuntimeError("builder crashed")

    seen: list[str] = []
    errors: list[str] = []
    started = run_coordinator(
        [ProjectRun("bad", lambda: True, boom), project("good", ["5"], seen)], tmp_path / "locks", lambda: FINE,
        lambda: NOW, lambda _: None, 1, 0, slots=2, max_five=90, max_week=95, pid=1,
        on_error=lambda name, error: errors.append(f"{name}: {error}"),
    )  # fmt: skip
    assert started == [("good", "5")] and errors == ["bad: builder crashed"]
    assert not list((tmp_path / "locks").glob("*.lock"))
