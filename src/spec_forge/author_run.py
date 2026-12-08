"""The test author step before the builder (DECISIONS 111): session, reply check, retry, written files, lock.

The author has no Write tool: its final reply carries the scenario files as file blocks, which are checked against the
write globs and written by the watcher. A bad reply is sent back once with the problem lines; a second bad reply stops
the job with `test author failed: <first problem>`. The files written are locked by sha256. The quality check and the
red gate on the base commit (the next slice) run on the files this step returns.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from spec_forge.red_gate import RedItem, plan_problems, red_gate_decision
from spec_forge.review import final_result_text
from spec_forge.test_author import (
    AuthorSettings,
    author_args,
    author_brief,
    author_path,
    author_prompt,
    move_author_files,
    receive_author_reply,
    save_test_lock,
)

RunAgent = Callable[[Sequence[str], Path], int]
MAX_RUNS = 2


@dataclass
class AuthorResult:
    status: str  # ok | stop | off
    files: list[str] = field(default_factory=list)
    note: str = ""


def run_author(
    root: Path,
    num: str,
    settings: AuthorSettings,
    run_agent: RunAgent,
    *,
    tasks_rel: str = "Docs/Tasks",
    check: Callable[[list[str]], Sequence[RedItem]] | None = None,
    reports_rel: str = "Docs/Reports",
) -> AuthorResult:
    """The author of task `num`; returns the files written and locked, or the reason it stopped."""
    if not settings.enabled:
        return AuthorResult("off")
    spec = next(iter(sorted((root / tasks_rel).glob(f"{num}-*.md"))), None) if (root / tasks_rel).is_dir() else None
    spec_text = spec.read_text(encoding="utf-8") if spec else ""
    reports = root / reports_rel
    reports.mkdir(parents=True, exist_ok=True)
    feedback = ""
    for attempt in range(1, MAX_RUNS + 1):
        (reports / f"testauthor-brief-{num}.md").write_text(
            author_brief(num, spec_text, settings, feedback), encoding="utf-8", newline="\n"
        )
        log = reports / f"testauthor-run-{num}.log"
        argv = [
            "-p",
            author_prompt(num, settings, reports_rel),
            "--model",
            settings.model,
            "--output-format",
            "stream-json",
            "--verbose",
            *author_args(settings),
        ]
        run_agent(argv, log)
        reply = final_result_text(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else ""
        outcome = receive_author_reply(root, num, settings, reply, attempt, MAX_RUNS)
        if outcome.action == "retry":
            feedback = outcome.line
            continue
        if outcome.action == "stop":
            return AuthorResult("stop", note=outcome.note)
        if check is not None:
            plan_file = root / author_path(settings.plan, num) if settings.plan else None
            plan = plan_file.read_text(encoding="utf-8") if plan_file is not None and plan_file.exists() else ""
            plan_lines = plan_problems(spec_text, plan) if settings.plan else []
            files = [name for name in outcome.files if name.lower().endswith(".json")]
            decision = red_gate_decision(list(check(files)), attempt, plan_lines, MAX_RUNS)
            if decision.action == "retry":
                feedback = decision.line
                continue
            if decision.action == "stop":
                top = _scenarios_top(settings)
                if top:
                    move_author_files(root, num, settings, top, reports)
                return AuthorResult("stop", note=decision.note)
        save_test_lock(root, num, outcome.files, settings)
        return AuthorResult("ok", files=outcome.files)
    return AuthorResult("stop", note="test author failed: no reply")


def _scenarios_top(settings: AuthorSettings) -> str:
    """The top folder of the first .json write glob (where the scenario files live)."""
    for glob in settings.write_globs:
        if glob.lower().endswith(".json") and "/" in glob.replace("\\", "/"):
            return glob.replace("\\", "/").split("/")[0]
    return ""
