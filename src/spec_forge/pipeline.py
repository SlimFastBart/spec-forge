"""The job pipeline (DECISIONS 107): builder, commit, review, verifier, one outcome for the loop.

`Pipeline.start` is a start_job for run_loop; `Pipeline.outcome` is its outcome_of. The builder, the commit, the verify
step and the agent runner are injected. Reports may carry the verdict as `Verdict:` (the library's line) or `Status:`
(the generic brief's line); a Status line is copied into a Verdict line first so the review and verifier steps see it.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from spec_forge.answer_round import FINDINGS_FORMAT, SECOND, AnswerSettings, run_answers
from spec_forge.author_run import run_author
from spec_forge.file_blocks import FileMarkers
from spec_forge.post_job import job_outcome
from spec_forge.red_gate import RedItem
from spec_forge.review import ReviewOutcome, ReviewSettings
from spec_forge.review_run import run_review
from spec_forge.runner import builder_args
from spec_forge.test_author import AuthorSettings
from spec_forge.verdicts import get_report_text_verdict
from spec_forge.verifier import VerifierSettings
from spec_forge.verifier_run import run_verifier

_STATUS = re.compile(r"(?im)^\W*status\s*[:=]\s*\**\s*(GREEN|NEEDS-EYES|RED)\b")


@dataclass(frozen=True)
class PipelineConfig:
    root: Path
    review: ReviewSettings
    author: AuthorSettings
    verifier: VerifierSettings
    markers: FileMarkers
    run_agent: Callable[[Sequence[str], Path], int]
    five: Callable[[], int | None] = lambda: None
    verify: Callable[[str], str] | None = None  # the adapter's verify step: returns its text (BUILD: PASS ...)
    commit: Callable[[str], None] | None = None  # commit the job's changes before the review reads the diff
    red_check: Callable[[list[str]], Sequence[RedItem]] | None = None  # the author's red gate (author_gate)
    stop_program: Callable[[list[str]], None] | None = None  # stops the program the verifier drove
    before: Callable[[str], None] | None = None  # runs before the builder (records the job base)
    builder_model: str = ""
    answers: AnswerSettings = AnswerSettings()  # the round after the review (DECISIONS 151); needs a commit step
    commit_answers: Callable[[str], None] | None = None  # the commit of that round; without it, commit
    permission_mode: str = "acceptEdits"  # of the author's session in that round, as the builder's
    allowed_tools: Sequence[str] = ()
    reports_rel: str = "Docs/Reports"


def outcome_word(verdict: str) -> str:
    """The loop's outcome word of a verdict: green, needs-eyes, red (also REVIEW-FAIL and NEEDS-ATTENTION), unknown."""
    return {
        "GREEN": "green",
        "NEEDS-EYES": "needs-eyes",
        "RED": "red",
        "REVIEW-FAIL": "red",
        "NEEDS-ATTENTION": "red",
    }.get(verdict, "unknown")


def ensure_verdict_line(report: Path) -> None:
    """Copy a `Status:` line into a `Verdict:` line (second line of the report) when the report has no Verdict line."""
    text = report.read_text(encoding="utf-8")
    if get_report_text_verdict(text) is not None:
        return
    found = _STATUS.search(text)
    if found:
        first, _, rest = text.partition("\n")
        report.write_text(f"{first}\nVerdict: {found.group(1).upper()}\n{rest}", encoding="utf-8", newline="\n")


def write_timing(report: Path, stages: dict[str, float]) -> None:
    """Put a `Timing: build 312s, verify 40s, ...` line under the verdict line (replacing an earlier one) and add a
    `Stats:` line when the report has none (DECISIONS 147). The Timing line sits at the top so the review and verifier
    sections, which end at the `Stats:` tail, never swallow it."""
    text = report.read_text(encoding="utf-8")
    line = "Timing: " + ", ".join(f"{name} {round(seconds)}s" for name, seconds in stages.items())
    if re.search(r"(?m)^Timing:.*$", text):
        text = re.sub(r"(?m)^Timing:.*$", line, text, count=1)
    else:
        lines = text.split("\n")
        at = next((i + 1 for i, row in enumerate(lines[:6]) if row.lower().startswith("verdict:")), min(1, len(lines)))
        lines.insert(at, line)
        text = "\n".join(lines)
    if not re.search(r"(?m)^Stats:", text):
        text = text.rstrip("\n") + "\nStats: " + line.removeprefix("Timing: ") + "\n"
    report.write_text(text, encoding="utf-8", newline="\n")


class Pipeline:
    def __init__(
        self, build: Callable[[str], int], config: PipelineConfig, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.build = build
        self.config = config
        self.clock = clock
        self._outcomes: dict[str, str] = {}
        self.notes: dict[str, str] = {}

    def outcome(self, job: str) -> str:
        return self._outcomes.get(job, "unknown")

    def _review(self, job: str, extra: str = "", suffix: str = "") -> ReviewOutcome:
        cfg = self.config
        return run_review(
            cfg.root,
            job,
            cfg.review,
            cfg.author,
            cfg.run_agent,
            five=cfg.five(),
            builder_model=cfg.builder_model,
            reports_rel=cfg.reports_rel,
            extra=extra,
            suffix=suffix,
        )

    def _answer(self, prompt: str, log: Path) -> int:
        cfg = self.config
        argv = builder_args(prompt, cfg.builder_model, cfg.permission_mode, cfg.answers.turns, cfg.allowed_tools)
        return cfg.run_agent(argv, log)

    def start(self, job: str) -> int:
        cfg = self.config
        if cfg.before is not None:
            cfg.before(job)
        authored = run_author(
            cfg.root, job, cfg.author, cfg.run_agent, check=cfg.red_check, reports_rel=cfg.reports_rel
        )
        if authored.status == "stop":
            self._outcomes[job] = "red"
            self.notes[job] = authored.note
            return 1
        stages: dict[str, float] = {}
        mark = self.clock()
        code = self.build(job)
        stages["build"] = self.clock() - mark
        report = cfg.root / cfg.reports_rel / f"{job}.md"
        if not report.is_file():
            self._outcomes[job] = "missing"
            return code
        ensure_verdict_line(report)
        mark = self.clock()
        verify_text = cfg.verify(job) if cfg.verify is not None else ""
        stages["verify"] = self.clock() - mark
        write_timing(report, stages)
        if cfg.commit is not None:
            cfg.commit(job)
        verdict = get_report_text_verdict(report.read_text(encoding="utf-8")) or ""
        mark = self.clock()
        commit = (cfg.commit_answers or cfg.commit) if cfg.answers.enabled else None
        review = self._review(job, FINDINGS_FORMAT if commit else "")
        stages["review"] = self.clock() - mark
        verdict = review.verdict or verdict
        if commit is not None:
            mark = self.clock()
            answered = run_answers(
                cfg.root,
                job,
                review,
                verify_text,
                author=self._answer,
                review_again=lambda extra: self._review(job, extra + FINDINGS_FORMAT, SECOND),
                verify=cfg.verify or (lambda _: ""),
                commit=commit,
                reports_rel=cfg.reports_rel,
            )
            verdict, verify_text = answered.verdict or verdict, answered.verify_text
            stages["answers"] = self.clock() - mark
        if verdict in ("GREEN", "NEEDS-EYES", "RED"):
            mark = self.clock()
            verified = run_verifier(
                cfg.root,
                job,
                cfg.verifier,
                cfg.markers,
                cfg.run_agent,
                verify_text=verify_text,
                builder_model=cfg.builder_model,
                stop_program=cfg.stop_program,
                reports_rel=cfg.reports_rel,
            )
            stages["verifier"] = self.clock() - mark
            verdict = verified.verdict or verdict
        write_timing(report, stages)
        self._outcomes[job] = outcome_word(verdict) if verdict else job_outcome(report)
        return code
