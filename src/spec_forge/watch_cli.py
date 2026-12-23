"""Run the watcher loop on one project (DECISIONS 102, 103).

  python -m spec_forge.watch_cli --project DIR --command "CMD" [--ticks N] [--interval S]
  python -m spec_forge.watch_cli --project DIR --builder-cmd "claude" [--settings FILE] [--git] [--model M]

The watcher keeps its state under DIR/.spec-forge (inbox/, agent_status.txt) and touches nothing else of the project's
own layout. --command runs in DIR with SPEC_FORGE_JOB set to the job name; its
exit code is the job's. Branches are not touched (no repo is passed to the loop).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.answer_round import read_answer_settings
from spec_forge.author_gate import make_red_check
from spec_forge.branch import commit_job_changes
from spec_forge.commandline import split_command
from spec_forge.file_blocks import read_file_markers
from spec_forge.job_review import save_job_base
from spec_forge.limit_samples import latest_limit
from spec_forge.loop import WatcherSettings, run_loop
from spec_forge.pipeline import Pipeline, PipelineConfig
from spec_forge.profile import ProfileError, allowed_tools_of, read_profile, run_verify
from spec_forge.red_gate import RedItem
from spec_forge.review import read_review_settings
from spec_forge.runner import run_to_log
from spec_forge.runner_lock import drop as drop_runner_lock
from spec_forge.runner_lock import take as take_runner_lock
from spec_forge.scout_cli import refresh_after_job
from spec_forge.start import make_start_job
from spec_forge.test_author import author_run_args, read_test_author_settings
from spec_forge.verifier import read_verifier_settings

STATE_DIR = ".spec-forge"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spec_forge.watch_cli", description="Run the watcher loop on one project.")
    parser.add_argument("--project", required=True, help="the project folder (state goes to .spec-forge inside it)")
    parser.add_argument("--command", default="", help="job command; runs in the project with SPEC_FORGE_JOB set")
    parser.add_argument("--builder-cmd", default="", help="builder executable, e.g. claude: runs the full pipeline")
    parser.add_argument("--settings", default="", help="session file with the review, verifier and fileMarkers objects")
    parser.add_argument(
        "--verify-command", default="", help="adapter verify command; its output feeds the verifier mode"
    )
    parser.add_argument("--git", action="store_true", help="work on task/<job> branches and commit the job's changes")
    parser.add_argument("--base-branch", default="")
    parser.add_argument("--model", default="")
    parser.add_argument(
        "--timeout-minutes", type=int, default=None, help="stop each claude session after N minutes (0 = no limit)"
    )
    parser.add_argument("--permission-mode", default="")
    parser.add_argument("--lane", default="builder")
    parser.add_argument("--ticks", type=int, default=1_000_000)
    parser.add_argument("--interval", type=float, default=30.0)
    parser.add_argument("--max-five", type=int, default=90)
    parser.add_argument("--max-week", type=int, default=95)
    return parser


def effective_timeout_minutes(flag: int | None, profile_value: int) -> int:
    """The flag wins when given (0 turns the limit off), else the profile's value."""
    return profile_value if flag is None else flag


def builder_pipeline(args: argparse.Namespace, project: Path) -> tuple[Callable[[str], int], Callable[[str], str]]:
    """The builder, review and verifier chain for run_loop: one claude command runs all three sessions."""
    cmd = split_command(args.builder_cmd)
    reports = project / "Docs" / "Reports"
    session = Path(args.settings) if args.settings else project / "no-settings.json"

    def run_agent(argv: Sequence[str], log: Path) -> int:
        limit = args.timeout_minutes * 60 if args.timeout_minutes else None
        return run_to_log([*cmd, *argv], log, cwd=project, timeout=limit)

    def verify(job: str) -> str:
        return run_verify(args.verify_command, project)

    def stop_program(stop: list[str]) -> None:
        subprocess.run(stop, cwd=project, capture_output=True, check=False, timeout=60)

    def commit(job: str) -> None:
        commit_job_changes(project, job, f"Job {job}")
        if refresh_after_job(project, job, run_agent):  # the knowledge base follows the code (DECISIONS 119)
            commit_job_changes(project, job, f"Job {job}: knowledge refresh")

    def commit_answers(job: str) -> None:
        commit_job_changes(project, job, f"Job {job}: answers to the review")

    def before(job: str) -> None:
        head = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        reports.mkdir(parents=True, exist_ok=True)
        save_job_base(reports, job, head.stdout.strip())

    if args.git:
        exclude = project / ".git" / "info" / "exclude"
        if exclude.parent.is_dir() and STATE_DIR not in (exclude.read_text() if exclude.exists() else ""):
            with exclude.open("a", encoding="utf-8") as handle:
                handle.write(f"{STATE_DIR}/\n")
    author = read_test_author_settings(session, args.model)

    def red_check(files: Sequence[str]) -> list[RedItem]:
        spec = next(iter(sorted((project / "Docs" / "Tasks").glob(f"{job_of(files)}-*.md"))), None)
        return make_red_check(
            project, job_of(files), author, spec.read_text(encoding="utf-8") if spec else "", catalogue(), run_base
        )(files)

    def job_of(files: Sequence[str]) -> str:
        return Path(files[0]).name.split("-")[0] if files else ""

    def catalogue() -> dict[str, Any]:
        path = project / author.steps if author.steps.lower().endswith(".json") else None
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path is not None and path.is_file() else {}
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def run_base(file: str) -> list[str]:
        scenario = Path(file).stem
        done = subprocess.run(
            [author.run_tool, *author_run_args(author.base_args, scenario)],
            cwd=project,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return (done.stdout + done.stderr).splitlines()

    pipeline = Pipeline(
        make_start_job(
            cmd,
            project,
            args.model,
            args.permission_mode,
            None,
            reports,
            args.allowed_tools,
            args.verify_command,
            args.timeout_minutes * 60 if args.timeout_minutes else None,
        ),
        PipelineConfig(
            root=project,
            review=read_review_settings(session),
            author=author,
            red_check=red_check if author.enabled and author.run_tool else None,
            verifier=read_verifier_settings(session, "Docs/Reports"),
            markers=read_file_markers(session),
            run_agent=run_agent,
            verify=verify,
            stop_program=stop_program,
            commit=commit if args.git else None,
            before=before if args.git else None,
            builder_model=args.model,
            answers=read_answer_settings(session),
            commit_answers=commit_answers if args.git else None,
            permission_mode=args.permission_mode,
            allowed_tools=args.allowed_tools,
        ),
    )
    return pipeline.start, pipeline.outcome


def main(argv: list[str] | None = None) -> int:
    return run_project(argv)[0]


def run_project(argv: list[str] | None = None) -> tuple[int, list[str]]:
    """The watch command as a function: (exit code, jobs started). The coordinator runs it for one tick."""
    args = build_parser().parse_args(argv)
    project = Path(args.project)
    if not project.is_dir():
        print(f"no such project folder: {project}", file=sys.stderr)
        return 2, []
    try:
        profile = read_profile(project)
    except ProfileError as error:
        print(str(error), file=sys.stderr)
        return 2, []
    args.builder_cmd = args.builder_cmd or profile.builder
    args.verify_command = args.verify_command or profile.verify
    args.settings = args.settings or (str(project / profile.settings) if profile.settings else "")
    args.git = args.git or profile.git
    args.base_branch = args.base_branch or profile.base_branch
    args.model = args.model or profile.model
    args.timeout_minutes = effective_timeout_minutes(args.timeout_minutes, profile.timeout_minutes)
    args.permission_mode = args.permission_mode or profile.permission_mode
    args.allowed_tools = allowed_tools_of(replace(profile, verify=args.verify_command))
    if not args.command and not args.builder_cmd:
        print("no --command or --builder-cmd: nothing to run a job with", file=sys.stderr)
        return 2, []
    state = project / STATE_DIR
    inbox = state / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    settings = WatcherSettings(
        inbox=inbox,
        lane=args.lane,
        status_file=state / "agent_status.txt",
        queue_order=[],
        priority={},
        max_five=args.max_five,
        max_week=args.max_week,
        tasks_dir=project / "Docs" / "Tasks" if (project / "Docs" / "Tasks" / "QUEUE.md").exists() else None,
        queue_log=state / "queue.log",
        events_file=state / "events.jsonl",
    )

    if args.builder_cmd:
        start_job, outcome_of = builder_pipeline(args, project)
        settings = replace(
            settings,
            repo=project if args.git else None,
            base_branch=args.base_branch,
            commit_exclude=profile.commit_ignore,
        )
    else:

        def start_job(job: str) -> int:
            env = {**os.environ, "SPEC_FORGE_JOB": job}
            argv = split_command(args.command)
            return subprocess.run(argv, cwd=project, env=env, check=False).returncode

        outcome_of = None

    def read_sample() -> dict[str, Any] | None:
        return latest_limit(project / "Docs" / "Reports", int(time.time()))

    lock = state / "runner.lock"
    holder = take_runner_lock(lock, os.getpid())
    if holder is not None:
        print(
            f"another runner (pid {holder}) is already taking jobs from {project}: stop it first "
            f"(two runners would run two builders on the same files)",
            file=sys.stderr,
        )
        return 3, []
    try:
        started = run_loop(
            settings, read_sample, datetime.now, start_job, time.sleep, args.ticks, args.interval, outcome_of=outcome_of
        )
    finally:
        drop_runner_lock(lock, os.getpid())
    return 0, started


if __name__ == "__main__":
    sys.exit(main())
