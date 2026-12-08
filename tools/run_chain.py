"""Run the specs of this example one after another on a throwaway copy, merging each green task into main.

    python tools/run_chain.py --seed DIR --specs DIR --work DIR [--sessions DIR] [--name NAME] --builder-cmd "claude"
    python tools/run_chain.py --existing PROJECT --specs DIR [--from N] --work DIR --builder-cmd "claude"

--seed is the starting project, --specs holds NNN-name.md files; --existing continues a project built earlier
(a git repository on main) with the specs numbered N and above; unknown options go to `spec-forge watch`.
For every spec (in name order): copy it into Docs/Tasks, queue it, run one watcher tick, read the outcome.
Green: merge task/NNN into main and go on. Anything else: stop and say which task. If SESSIONS/NNN.json exists it
replaces the project's session file before that task (the verifier is only switched on for the last task, when the
program can be run). Costs about USD 2 to 3 with a real claude.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from spec_forge.eval_run import EvalCase, RunJob, log_metrics, prepare, watch_job


def git(project: Path, *args: str) -> None:
    identity = ["-c", "user.name=spec-forge chain", "-c", "user.email=chain@example.invalid"]
    subprocess.run(["git", "-C", str(project), *identity, *args], capture_output=True, check=True)


def run_chain(
    seed: Path | None,
    specs_dir: Path,
    sessions: Path | None,
    name: str,
    work: Path,
    run_job: RunJob,
    existing: Path | None = None,
    first: int = 1,
) -> int:
    specs = [s for s in sorted(specs_dir.glob("[0-9]*.md")) if int(s.name.split("-")[0]) >= first]
    project: Path | None = existing
    total_cost = 0.0
    for spec in specs:
        job = spec.name.split("-")[0]
        if project is None:
            assert seed is not None
            project = prepare(EvalCase(name, seed, spec, job, "green"), work, message="Initial commit")
        else:
            git(project, "checkout", "-q", "main")
            session = sessions / f"{job}.json" if sessions else None
            if session is not None and session.is_file():
                shutil.copy(session, project / "spec-forge-session.json")
            target = project / "Docs" / "Tasks" / spec.name
            if spec.resolve() != target.resolve():
                shutil.copy(spec, target)
            (project / ".spec-forge" / "inbox").mkdir(parents=True, exist_ok=True)
            (project / ".spec-forge" / "inbox" / f"{job}.run").write_text("", encoding="utf-8")
            git(project, "add", "-A")
            git(project, "commit", "-q", "--allow-empty", "-m", f"Add task {job}")
        outcome = run_job(project, job)
        turns, cost = log_metrics(project / "Docs" / "Reports", job)
        total_cost += cost
        print(f"task {job}: {outcome} ({turns} turns, USD {cost:.2f})", flush=True)
        if outcome != "green":
            print(f"stopped at task {job}; the branch task/{job} is in {project}")
            return 1
        git(project, "checkout", "-q", "main")
        git(project, "merge", "--no-ff", "-q", f"task/{job}", "-m", f"Merge task {job}")
    print(f"all {len(specs)} tasks green and merged, USD {total_cost:.2f}, project in {project}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed")
    parser.add_argument("--existing")
    parser.add_argument("--from", dest="first", type=int, default=1)
    parser.add_argument("--specs", required=True)
    parser.add_argument("--sessions")
    parser.add_argument("--name", default="project")
    parser.add_argument("--work", required=True)
    args, extra = parser.parse_known_args(argv)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    sessions = Path(args.sessions) if args.sessions else None
    if not args.seed and not args.existing:
        parser.error("give --seed or --existing")
    existing = Path(args.existing) if args.existing else None
    seed = Path(args.seed) if args.seed else None
    return run_chain(seed, Path(args.specs), sessions, args.name, work, watch_job(extra), existing, args.first)


if __name__ == "__main__":
    sys.exit(main())
