"""Watcher slice 6: the loop. Each tick decides (tick.py), writes the status line, starts a job,
moves its run file to done/ as .consumed, and writes the outcome from the job's report (DECISIONS 028, 033).
With a repo, the job runs on task/<job> and its changes are committed there (DECISIONS 035).
Clock, job start, sleep and the report path are passed in, so tests run without waiting or Claude.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.branch import commit_job_changes, start_task_branch
from spec_forge.deps import dep_block, spec_deps
from spec_forge.events import append_event
from spec_forge.post_job import job_outcome
from spec_forge.queue_file import read_queue_states, read_redo
from spec_forge.queue_write import set_queue_row
from spec_forge.tick import decide_tick
from spec_forge.watcher import write_status


@dataclass(frozen=True)
class WatcherSettings:
    inbox: Path
    lane: str
    status_file: Path
    queue_order: Sequence[str]
    priority: Mapping[str, int]
    max_five: int
    max_week: int
    late_week_reset: bool = False
    repo: Path | None = None
    base_branch: str = "main"
    commit_exclude: tuple[str, ...] = ()
    events_file: Path | None = None
    tasks_dir: Path | None = None
    queue_file: Path | None = None
    queue_log: Path | None = None
    verdicts_file: Path | None = None
    read_priority: Callable[[], Mapping[str, int]] | None = None
    haiku_analysis: Callable[[str], bool] | None = None


def dependency_check(settings: WatcherSettings) -> Callable[[str], list[str]] | None:
    """The hold check for one tick (DECISIONS 041): reads QUEUE.md and the owner's verdicts fresh each time.
    None when the paths are not set, so the watcher takes the first job as before."""
    if settings.tasks_dir is None or settings.queue_file is None or settings.verdicts_file is None:
        return None
    rows = read_queue_states(settings.queue_file)
    redo = read_redo(settings.verdicts_file)
    tasks_dir = settings.tasks_dir

    def check(job: str) -> list[str]:
        spec = next(iter(sorted(tasks_dir.glob(f"{job}-*.md"))), None)
        if spec is None:
            return []
        deps = spec_deps(spec.read_bytes().decode("utf-8").splitlines())
        return dep_block(deps, rows, redo)

    return check


_OUTCOME_ROWS = {
    "green": ("done", "GREEN", ""),
    "needs-eyes": ("done", "NEEDS-EYES", ""),
    "red": ("failed", "RED", ""),
    "missing": ("failed", "", "no report"),
    "unknown": ("failed", "", "outcome unknown"),
    "interrupted": ("failed", "", "interrupted: agent stopped while running"),
}


def write_job_row(settings: WatcherSettings, job: str, now: datetime, outcome: str | None) -> None:
    """Set the job's QUEUE row: running when outcome is None, else done/failed with the verdict. Does nothing when
    the paths are not set or the job has no spec file (a row needs one); a bad row never stops the loop."""
    if settings.tasks_dir is None or settings.queue_log is None:
        return
    spec = next(iter(sorted(settings.tasks_dir.glob(f"{job}-*.md"))), None)
    if spec is None:
        return
    status, verdict, note = (
        ("running", "", "") if outcome is None else _OUTCOME_ROWS.get(outcome, _OUTCOME_ROWS["unknown"])
    )
    try:
        set_queue_row(settings.tasks_dir, settings.queue_log, now, job, spec.name, status, verdict, note)
    except (ValueError, OSError):
        pass


def recover_interrupted(settings: WatcherSettings, now: datetime) -> str | None:
    """A status file that still says RUNNING <job> when the loop starts means the last agent died mid-job (DECISIONS
    130): mark its QUEUE row failed, move its run file to inbox/done as .interrupted so it is not started again by
    itself, and say so in the status file. Returns the job, or None when there was nothing to repair."""
    try:
        text = settings.status_file.read_text(encoding="utf-8")
    except OSError:
        return None
    found = re.search(r"\bRUNNING (\S+)\s*$", text)
    if found is None:
        return None
    job = found.group(1)
    write_job_row(settings, job, now, "interrupted")
    append_event(settings.events_file, now, "job_interrupted", job=job)
    run_file = settings.inbox / f"{job}.run"
    if run_file.exists() and not _queued_after(run_file, text):
        done = settings.inbox / "done"
        done.mkdir(exist_ok=True)
        run_file.rename(done / f"{job}-{now.strftime('%Y%m%dT%H%M%S')}.interrupted")
    write_status(settings.status_file, f"INTERRUPTED {job} (agent stopped while running)", now)
    return job


def _queued_after(run_file: Path, status_text: str) -> bool:
    """True when the run file is newer than the status line: the owner queued the job again after the crash, so it is
    a new request and must not be thrown away with the old one (DECISIONS 144). Unreadable times count as old."""
    try:
        written = datetime.fromisoformat(status_text.split()[0])
        return datetime.fromtimestamp(run_file.stat().st_mtime) > written
    except (ValueError, IndexError, OSError):
        return False


def consume_job(inbox: Path, job: str, now: datetime) -> Path:
    """Move inbox/<job>.run to inbox/done/<job>-<stamp>.consumed (the PowerShell naming)."""
    done = inbox / "done"
    done.mkdir(exist_ok=True)
    target = done / f"{job}-{now.strftime('%Y%m%dT%H%M%S')}.consumed"
    (inbox / f"{job}.run").rename(target)
    return target


def run_loop(
    settings: WatcherSettings,
    read_sample: Callable[[], Mapping[str, Any] | None],
    clock: Callable[[], datetime],
    start_job: Callable[[str], int],
    sleep: Callable[[float], None],
    ticks: int,
    interval: float,
    report_path: Callable[[str], Path] | None = None,
    outcome_of: Callable[[str], str] | None = None,
) -> list[str]:
    """Run ticks; return the jobs started, in order. The outcome comes from outcome_of (the pipeline), else from the
    report at report_path; with neither it is 'unknown'."""
    started: list[str] = []
    recover_interrupted(settings, clock())
    for _ in range(ticks):
        now = clock()
        decision = decide_tick(
            settings.inbox,
            settings.lane,
            list(settings.queue_order),
            settings.read_priority() if settings.read_priority is not None else settings.priority,
            read_sample(),
            now,
            settings.max_five,
            settings.max_week,
            late_week_reset=settings.late_week_reset,
            blocked=dependency_check(settings),
            haiku_analysis=settings.haiku_analysis,
        )
        if decision.action == "run" and decision.job is not None:
            job = decision.job
            write_status(settings.status_file, f"RUNNING {job}", now)
            if settings.repo is not None and settings.lane == "builder":
                start_task_branch(settings.repo, job, settings.base_branch)
            write_job_row(settings, job, now, None)
            append_event(settings.events_file, now, "job_started", job=job)
            code = start_job(job)
            consume_job(settings.inbox, job, now)
            if outcome_of is not None:
                outcome = outcome_of(job)
            else:
                outcome = job_outcome(report_path(job)) if report_path is not None else "unknown"
            if settings.repo is not None and settings.lane == "builder":
                commit_job_changes(settings.repo, job, f"Job {job}: {outcome} (exit {code})", settings.commit_exclude)
            ended = clock()
            write_job_row(settings, job, ended, outcome)
            append_event(settings.events_file, ended, "job_finished", job=job, outcome=outcome, exit=code)
            write_status(settings.status_file, f"DONE {job} {outcome} (exit {code})", ended)
            started.append(job)
        else:
            text = decision.action if not decision.reason else f"{decision.action} ({decision.reason})"
            write_status(settings.status_file, text, now)
        sleep(interval)
    return started
