"""One review step after a job (DECISIONS 104): the loop wiring of the review library.

Reads the finished job (spec, report, diff against the recorded job base), runs the scripted audit, writes the brief,
starts the reviewer through an injected `run_agent(argv, log) -> exit code` (argv without the executable; the log is
a stream-json file the agent writes), saves the review from the final message, applies the verdict rule and adds the
'## Review' section to the report.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from spec_forge.job_review import job_base, job_review_input
from spec_forge.review import (
    ReviewOutcome,
    ReviewSettings,
    add_review_to_report,
    final_result_text,
    new_review_brief,
    review_args,
    review_audit,
    review_model,
    review_outcome,
    review_prompt,
    review_state,
    save_review_capture,
)
from spec_forge.test_author import AuthorSettings
from spec_forge.verdicts import get_report_text_verdict

RunAgent = Callable[[Sequence[str], Path], int]


def run_review(
    root: Path,
    num: str,
    settings: ReviewSettings,
    author: AuthorSettings,
    run_agent: RunAgent,
    *,
    five: int | None = None,
    builder_model: str = "",
    batch: str = "",
    head: str = "HEAD",
    tasks_rel: str = "Docs/Tasks",
    reports_rel: str = "Docs/Reports",
    extra: str = "",
    suffix: str = "",
) -> ReviewOutcome:
    """The review of job `num`; returns the outcome and has already written review-<num>.md and the report section.
    `extra` is added to the brief; with a `suffix` the brief, log and review get their own files (a second review)."""
    name = f"{num}{suffix}"
    reports = root / reports_rel
    report_file = reports / f"{num}.md"
    report_text = report_file.read_text(encoding="utf-8") if report_file.is_file() else ""
    verdict = get_report_text_verdict(report_text) or ""
    spec_file = (
        next(iter(sorted((root / tasks_rel).glob(f"{num}-*.md"))), None) if (root / tasks_rel).is_dir() else None
    )
    spec_text = spec_file.read_text(encoding="utf-8") if spec_file else ""
    state = review_state(num, spec_text, verdict, five, settings.max_five) if settings.enabled else "off"
    if state in ("off", "none"):
        return review_outcome(num, verdict, [], "", state)
    base = job_base(root, num, head, batch, reports_rel)
    found = job_review_input(root, num, base.sha, head, settings, author, tasks_rel, reports_rel)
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
    text = ""
    if state == "run" and base.sha:
        brief = new_review_brief(
            name,
            found.spec,
            found.report,
            rows,
            found.stat,
            base.sha,
            reports_rel,
            base.note,
            head,
            settings.skill,
            found.runs.items if found.runs else None,
        )
        reports.mkdir(parents=True, exist_ok=True)
        (reports / f"review-brief-{name}.md").write_text(brief + extra, encoding="utf-8", newline="\n")
        log = reports / f"review-run-{name}.log"
        argv = [
            "-p",
            review_prompt(name, settings.skill, reports_rel),
            "--model",
            review_model(builder_model, settings.model),
            "--output-format",
            "stream-json",
            "--verbose",
            *review_args(settings.turns),
        ]
        run_agent(argv, log)
        final = final_result_text(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else ""
        text = save_review_capture(reports, name, final)
    outcome = review_outcome(num, verdict, rows, text, state)
    report_file.write_text(add_review_to_report(report_text, outcome, rows), encoding="utf-8", newline="\n")
    return replace(outcome, text=text)
