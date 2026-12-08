"""The inputs of the review for one finished job: job base, scenario runs and the git diff (DECISIONS 079).

Port of Save-JobBase, Get-JobBase, Get-ScenarioRuns, Get-JobReviewInput and Get-JobAuditText (core/review_lib.ps1).
Git runs as a subprocess in the project folder and only reads; a failing git command gives no lines, as 2>$null did.
"""

from __future__ import annotations

import fnmatch
import posixpath
import re
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from spec_forge.review import (
    ReviewSettings,
    ScenarioRun,
    format_review_audit,
    merge_run_lines,
    review_audit,
    select_history_since,
)
from spec_forge.test_author import AuthorSettings, author_path


@dataclass(frozen=True)
class JobBase:
    sha: str
    note: str


@dataclass
class JobRuns:
    since: datetime | None
    items: list[ScenarioRun] = field(default_factory=list)

    def history(self) -> dict[str, list[str]]:
        """Scenario id to history lines, the shape the audit takes."""
        return {item.id: list(item.lines) for item in self.items}


@dataclass
class JobReviewInput:
    added: list[str]
    root: str
    runs: JobRuns | None
    spec: str
    report: str
    files: list[str]
    diff: str
    stat: str
    tests_doc: str
    settings: ReviewSettings


def git_lines(root: Path, *args: str) -> list[str]:
    """The output lines of a read-only git command in root; none when git fails."""
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    return done.stdout.splitlines() if done.returncode == 0 else []


def save_job_base(reports_dir: Path, num: str, sha: str) -> None:
    """Record the job base (HEAD before the task branch is made) in jobbase-<num>.txt; nothing without a sha."""
    if sha:
        (reports_dir / f"jobbase-{num}.txt").write_bytes(f"{sha.strip()}\n".encode())


def job_base(root: Path, num: str, head: str, batch: str, reports_rel: str = "Docs/Reports") -> JobBase:
    """The recorded job base; without a record the merge-base of head with the batch branch and a note saying so."""
    record = root / reports_rel / f"jobbase-{num}.txt"
    if record.exists():
        sha = record.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{7,40}", sha, re.IGNORECASE):
            return JobBase(sha, "")
    merge_base = next(iter(git_lines(root, "merge-base", head, batch)), "") if batch else ""
    note = (
        f"No job base record ({reports_rel}/jobbase-{num}.txt): the base is the merge-base of {head} with "
        f"{batch or 'no batch branch'}."
    )
    return JobBase(merge_base.strip(), note)


def _since(record: Path) -> datetime | None:
    return datetime.fromtimestamp(record.stat().st_mtime, UTC) if record.exists() else None


def scenario_runs(
    root: Path,
    num: str,
    files: list[str],
    settings: ReviewSettings,
    author: AuthorSettings,
    reports_rel: str = "Docs/Reports",
) -> JobRuns | None:
    """The history lines and PNG paths of the job's scenario files since the job base was written. None without the
    scenarioHistory setting. The watcher's own run lines (the red gate ran before the job base) are merged in."""
    if not settings.scenario_history:
        return None
    pattern = (settings.scenario_glob or "*Scenarios/*.json").replace("**", "*")
    since = _since(root / reports_rel / f"jobbase-{num}.txt")
    runs_file = root / author_path(author.runs, num) if author.runs else None
    runs_text = runs_file.read_text(encoding="utf-8") if runs_file and runs_file.exists() else ""
    items: list[ScenarioRun] = []
    for name in files:
        if not name or not fnmatch.fnmatchcase(name, pattern):
            continue
        scenario_id = posixpath.splitext(posixpath.basename(name))[0]
        history = root / settings.scenario_history.replace("{id}", scenario_id)
        lines = select_history_since(history.read_text(encoding="utf-8"), since) if history.exists() else []
        lines = merge_run_lines(lines, runs_text, scenario_id)
        pngs: list[str] = []
        if settings.scenario_shots:
            rel = settings.scenario_shots.replace("{id}", scenario_id).rstrip("/")
            folder = root / rel
            if folder.is_dir():
                for png in sorted(folder.glob("*.png")):
                    if since is None or datetime.fromtimestamp(png.stat().st_mtime, UTC) >= since:
                        pngs.append(f"{rel}/{png.name}")
        items.append(ScenarioRun(scenario_id, lines, pngs))
    return JobRuns(since, items)


def _text(path: Path | None) -> str:
    return path.read_text(encoding="utf-8") if path is not None and path.is_file() else ""


def job_review_input(
    root: Path,
    num: str,
    base: str,
    head: str,
    settings: ReviewSettings,
    author: AuthorSettings,
    tasks_rel: str = "Docs/Tasks",
    reports_rel: str = "Docs/Reports",
) -> JobReviewInput:
    """The audit input of one finished job from the repo: spec, report, changed and added files, diff, diff stat and
    the test catalogue, between base and head."""
    spec = next(iter(sorted((root / tasks_rel).glob(f"{num}-*.md"))), None) if (root / tasks_rel).is_dir() else None
    span = f"{base}...{head}"
    files = git_lines(root, "diff", "--name-only", span)
    return JobReviewInput(
        added=git_lines(root, "diff", "--name-only", "--diff-filter=A", span),
        root=str(root),
        runs=scenario_runs(root, num, files, settings, author, reports_rel),
        spec=_text(spec),
        report=_text(root / reports_rel / f"{num}.md"),
        files=files,
        diff="\n".join(git_lines(root, "diff", span)),
        stat="\n".join(git_lines(root, "diff", "--stat", span)),
        tests_doc=_text(root / settings.tests_doc) if settings.tests_doc else "",
        settings=settings,
    )


def job_audit_text(
    root: Path,
    num: str,
    base: str,
    head: str,
    settings: ReviewSettings,
    author: AuthorSettings,
) -> str:
    """The audit table of a finished job (a dry run on an old job)."""
    found = job_review_input(root, num, base, head, settings, author)
    rows = review_audit(
        found.spec,
        found.report,
        found.files,
        found.diff,
        found.tests_doc,
        settings,
        runs=found.runs.history() if found.runs else None,
        added=found.added,
        root=found.root,
    )
    return format_review_audit(rows)
