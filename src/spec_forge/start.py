"""Watcher slice 7: the real start_job. Finds the spec for a job, builds the brief and the builder call,
runs it with its log, returns the exit code. The builder command is passed in (["claude"] in production,
a fake in tests). The brief is spec-forge's generic one (DECISIONS 032); the turn budget comes from the
spec header unless max_turns is given (DECISIONS 031, 029).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from spec_forge.analysis_run import run_analysis
from spec_forge.answers import answer_rounds as count_answer_rounds
from spec_forge.brief import build_brief, job_max_turns
from spec_forge.runner import builder_args, run_to_log


def builder_call(
    job: str,
    project_root: Path,
    model: str,
    permission_mode: str,
    max_turns: int | None,
    log_dir: Path,
    builder_cmd: Sequence[str],
    allowed_tools: Sequence[str] = (),
    verify_command: str = "",
) -> tuple[list[str], Path]:
    """The argv to run for job, and the log file it writes. Raises FileNotFoundError when no spec exists."""
    specs = sorted((project_root / "Docs" / "Tasks").glob(f"{job}-*.md"))
    if not specs:
        raise FileNotFoundError(f"no spec for job {job} in {project_root / 'Docs' / 'Tasks'}")
    spec_text = specs[0].read_text(encoding="utf-8")
    budget = max_turns if max_turns is not None else job_max_turns(spec_text, model)
    prompt = build_brief(job, specs[0].name, spec_text, budget, verify_command=verify_command)
    argv = [*builder_cmd, *builder_args(prompt, model, permission_mode, budget, allowed_tools)]
    return argv, log_dir / f"run-{job}.log"


def make_start_job(
    builder_cmd: Sequence[str],
    project_root: Path,
    model: str,
    permission_mode: str,
    max_turns: int | None,
    log_dir: Path,
    allowed_tools: Sequence[str] = (),
    verify_command: str = "",
    timeout: float | None = None,
) -> Callable[[str], int]:
    """A start_job for run_loop: runs the builder for a job in the project folder, logging to run-<job>.log."""
    log_dir.mkdir(parents=True, exist_ok=True)

    def start(job: str) -> int:
        argv, log = builder_call(
            job, project_root, model, permission_mode, max_turns, log_dir, builder_cmd, allowed_tools, verify_command
        )
        return run_to_log(argv, log, cwd=project_root, timeout=timeout)

    return start


MAX_QUESTION_ROUNDS = 2
_ANALYZE_JOB = re.compile(r"analyze-([a-z]\d{2,3})")


def make_start_analysis(
    tracker: Path,
    lock: Path,
    tasks_rel: str,
    project_root: Path,
    model: str,
    builder_cmd: Sequence[str],
    log_dir: Path,
    clock: Callable[[], datetime],
) -> Callable[[str], int]:
    """A start for an analysis, by tracker item id (DECISIONS 053).

    The answer rounds come from the answers file (DECISIONS 054).
    """
    log_dir.mkdir(parents=True, exist_ok=True)

    def start(item_id: str) -> int:
        draft = project_root / tasks_rel / "drafts" / f"{item_id}-analysis.md"
        run_analysis(
            item_id=item_id,
            tracker=tracker,
            lock=lock,
            draft=draft,
            tasks_rel=tasks_rel,
            model=model,
            builder_cmd=builder_cmd,
            answer_rounds=count_answer_rounds(project_root / tasks_rel / "drafts", item_id),
            max_rounds=MAX_QUESTION_ROUNDS,
            now=clock(),
            cwd=project_root,
            log=log_dir / f"analyze-{item_id}.log",
        )
        return 0

    return start


def make_dispatch(
    start_builder: Callable[[str], int],
    start_analysis: Callable[[str], int],
) -> Callable[[str], int]:
    """Send analyze-<id> to the analyst and every other job to the builder (DECISIONS 053)."""

    def dispatch(job: str) -> int:
        match = _ANALYZE_JOB.fullmatch(job)
        if match is not None:
            return start_analysis(match.group(1))
        return start_builder(job)

    return dispatch
