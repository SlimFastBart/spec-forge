"""One verifier step after a job (DECISIONS 105): the loop wiring of the verifier library.

Picks the mode from the verdict and the build result, writes the brief, starts the verifier through an injected
`run_agent(argv, log) -> exit code` (argv without the executable; the log is a stream-json file), saves its report
from the file block in the final reply, applies the verdict rule and writes the '## Verifier' report section.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from spec_forge.file_blocks import FileMarkers, block_help
from spec_forge.review import final_result_text
from spec_forge.verdicts import get_report_text_verdict
from spec_forge.verifier import (
    VerifierOutcome,
    VerifierSettings,
    build_passed,
    save_verifier_report,
    set_verifier_section,
    verifier_args,
    verifier_brief,
    verifier_mode,
    verifier_mode_outcome,
    verifier_model,
    verifier_must_check,
    verifier_path,
    verifier_prompt,
)

RunAgent = Callable[[Sequence[str], Path], int]


def run_verifier(
    root: Path,
    num: str,
    settings: VerifierSettings,
    markers: FileMarkers,
    run_agent: RunAgent,
    *,
    verify_text: str = "",
    pngs: Sequence[str] = (),
    builder_model: str = "",
    stop_program: Callable[[list[str]], None] | None = None,
    tasks_rel: str = "Docs/Tasks",
    reports_rel: str = "Docs/Reports",
) -> VerifierOutcome:
    """The verifier of job `num`; returns the outcome and has already written the verifier report and the report
    section. Off, skipped (no GREEN/NEEDS-EYES, and no RED with a passing build) and unavailable never change the
    verdict. After the session the program is stopped with `tool stop_args` of the settings (through stop_program, an
    error there is ignored), also when the session left no report."""
    reports = root / reports_rel
    report_file = reports / f"{num}.md"
    report_text = report_file.read_text(encoding="utf-8") if report_file.is_file() else ""
    verdict = get_report_text_verdict(report_text) or ""
    if not settings.enabled:
        return VerifierOutcome(verdict, "verifier off", True, [])
    mode = verifier_mode(verdict, build_passed(verify_text))
    if mode == "skip":
        return VerifierOutcome(verdict, "verifier skipped", True, [])
    spec_file = (
        next(iter(sorted((root / tasks_rel).glob(f"{num}-*.md"))), None) if (root / tasks_rel).is_dir() else None
    )
    spec_text = spec_file.read_text(encoding="utf-8") if spec_file else ""
    plan_file = root / verifier_path(settings.plan, num) if settings.plan else None
    plan_text = plan_file.read_text(encoding="utf-8") if plan_file is not None and plan_file.is_file() else ""
    rel = verifier_path(settings.report, num)
    brief = verifier_brief(
        num,
        spec_text,
        plan_text,
        pngs,
        settings,
        block_help(markers, rel),
        builder_report=report_text if mode == "evidence" else "",
    )
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"verify-brief-{num}.md").write_text(brief, encoding="utf-8", newline="\n")
    log = reports / f"verify-run-{num}.log"
    argv = [
        "-p",
        verifier_prompt(num, settings, reports_rel),
        "--model",
        verifier_model(builder_model, settings.model),
        "--output-format",
        "stream-json",
        "--verbose",
        *verifier_args(num, settings),
    ]
    try:
        run_agent(argv, log)
    finally:
        stop_the_program(settings, stop_program)
    reply = final_result_text(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else ""
    text = save_verifier_report(root, num, settings, markers, reply)
    outcome = verifier_mode_outcome(mode, verdict, text, verifier_must_check(plan_text))
    report_file.write_text(
        set_verifier_section(report_text, outcome, outcome.note, rel, text), encoding="utf-8", newline="\n"
    )
    return outcome


def stop_the_program(settings: VerifierSettings, stop_program: Callable[[list[str]], None] | None) -> None:
    """Stop the program the verifier drove: `tool stop_args`. Never raises; no tool or no args means nothing to stop."""
    if stop_program is None or not settings.tool or not settings.stop_args:
        return
    try:
        stop_program([settings.tool, *settings.stop_args])
    except Exception:  # a failed stop must not lose the verifier's report
        return
