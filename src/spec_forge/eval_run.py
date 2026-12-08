"""The eval suite: reference tasks run on temporary copies of a project, outcome compared with the expected one.

`spec-forge eval --cases cases.json --work DIR [watch options such as --builder-cmd ...]` (DECISIONS 129). It is the
test suite of the agent itself: change a prompt, run the cases, see whether green stays green and red stays red, and
what it cost. Each case copies its project template, adds the spec, runs one watcher tick and reads the outcome.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from spec_forge.watch_cli import STATE_DIR, run_project

OUTCOMES = ("green", "needs-eyes", "red")
RunJob = Callable[[Path, str], str]


@dataclass(frozen=True)
class EvalCase:
    id: str
    project: Path  # the template folder, never changed
    spec: Path
    job: str
    expect: str


@dataclass(frozen=True)
class EvalResult:
    id: str
    expect: str
    outcome: str
    ok: bool
    turns: int
    cost: float
    seconds: float


def read_cases(path: Path) -> list[EvalCase]:
    """Read cases.json; paths inside are relative to the file. Raises ValueError with a plain message."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ValueError(f"cannot read {path}: {error.strerror}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error
    entries = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{path} lists no cases")
    cases: list[EvalCase] = []
    for entry in entries:
        fields = ("id", "project", "spec", "job", "expect")
        if not isinstance(entry, dict) or not all(isinstance(entry.get(f), str) for f in fields):
            raise ValueError(f"{path}: every case needs {', '.join(fields)} as text")
        if entry["expect"] not in OUTCOMES:
            raise ValueError(f"{path}: case {entry['id']}: expect must be one of {', '.join(OUTCOMES)}")
        cases.append(
            EvalCase(
                entry["id"], path.parent / entry["project"], path.parent / entry["spec"], entry["job"], entry["expect"]
            )
        )
    return cases


def log_metrics(reports: Path, job: str) -> tuple[int, float]:
    """Turns and cost over the result events of every claude log of the job (builder, review, verifier, author)."""
    turns, cost = 0, 0.0
    if not reports.is_dir():
        return turns, cost
    for log in sorted(reports.glob(f"*{job}.log")):
        for line in reversed(log.read_text(encoding="utf-8", errors="replace").splitlines()):
            if '"type":"result"' not in line.replace(" ", ""):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            turns += int(event.get("num_turns") or 0)
            cost += float(event.get("total_cost_usd") or 0)
            break
    return turns, round(cost, 4)


def _git(project: Path, *args: str) -> None:
    identity = ["-c", "user.name=spec-forge eval", "-c", "user.email=eval@example.invalid"]
    subprocess.run(["git", "-C", str(project), *identity, *args], capture_output=True, check=True)


def prepare(case: EvalCase, work: Path, message: str = "Eval start") -> Path:
    """A fresh copy of the template in work/<id> with the spec in Docs/Tasks, committed, and the job queued."""
    project = work / case.id
    if project.exists():
        shutil.rmtree(project)
    shutil.copytree(case.project, project, ignore=shutil.ignore_patterns(STATE_DIR, ".git", "__pycache__"))
    tasks = project / "Docs" / "Tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    shutil.copy(case.spec, tasks / case.spec.name)
    _git(project, "init", "-q", "-b", "main")
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "-m", message)
    inbox = project / STATE_DIR / "inbox"
    inbox.mkdir(parents=True)
    (inbox / f"{case.job}.run").write_text("", encoding="utf-8")
    return project


def run_eval(cases: Sequence[EvalCase], work: Path, run_job: RunJob) -> list[EvalResult]:
    """Run every case; a crash is the outcome `error` and does not stop the others."""
    results: list[EvalResult] = []
    for case in cases:
        started = time.monotonic()
        project = prepare(case, work)
        try:
            outcome = run_job(project, case.job)
        except Exception:  # noqa: BLE001 (one broken case must not hide the others)
            outcome = "error"
        turns, cost = log_metrics(project / "Docs" / "Reports", case.job)
        results.append(
            EvalResult(
                case.id, case.expect, outcome, outcome == case.expect, turns, cost, round(time.monotonic() - started, 1)
            )
        )
    return results


def render_table(results: Sequence[EvalResult]) -> str:
    lines = ["| case | expected | outcome | result | turns | cost USD | seconds |", "|---|---|---|---|---|---|---|"]
    for r in results:
        verdict = "ok" if r.ok else "FAIL"
        lines.append(f"| {r.id} | {r.expect} | {r.outcome} | {verdict} | {r.turns} | {r.cost:.2f} | {r.seconds:.0f} |")
    bad = sum(1 for r in results if not r.ok)
    total_cost = sum(r.cost for r in results)
    lines.append(f"\n{bad} of {len(results)} cases differ from the expected outcome; total cost USD {total_cost:.2f}")
    return "\n".join(lines)


def watch_job(extra_args: Sequence[str]) -> RunJob:
    """The real job runner: one watcher tick in the copy, outcome from its status file."""

    def run_job(project: Path, job: str) -> str:
        code, _started = run_project(["--project", str(project), *extra_args, "--ticks", "1", "--interval", "0"])
        if code != 0:
            raise RuntimeError(f"watch exited with {code}")
        status = (project / STATE_DIR / "agent_status.txt").read_text(encoding="utf-8")
        found = re.findall(rf"DONE {re.escape(job)} (\S+)", status)
        return found[-1] if found else "unknown"

    return run_job


def main(argv: Sequence[str] | None = None, run_job: RunJob | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spec-forge eval", description="Options not listed here go to `watch`.")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--work", required=True, help="folder for the temporary copies and eval-results.json")
    args, extra = parser.parse_known_args(argv)
    try:
        cases = read_cases(Path(args.cases))
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    results = run_eval(cases, work, run_job or watch_job(extra))
    (work / "eval-results.json").write_text(json.dumps([asdict(r) for r in results], indent=2) + "\n", encoding="utf-8")
    print(render_table(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
