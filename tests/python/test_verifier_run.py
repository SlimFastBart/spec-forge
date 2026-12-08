"""One verifier step after a job (DECISIONS 105): mode, brief, session, saved report, verdict and report section."""

import json
from collections.abc import Sequence
from pathlib import Path

from spec_forge.file_blocks import FileMarkers
from spec_forge.verifier import VerifierSettings
from spec_forge.verifier_run import RunAgent, run_verifier

MARKERS = FileMarkers(open="<<<FILE {path}>>>", end="<<<END>>>")
SETTINGS = VerifierSettings(
    enabled=True, model="sonnet", turns=9, command="ue-run", report="Docs/Reports/verify-{id}.md"
)
SPEC = "# Task 001\n\n## Acceptance criteria\n1. the popup shows the score\n"
REPORT = "# Report 001\nVerdict: GREEN\n\nbody\n\nStats: 1 turn\n"
BUILD_OK = "BUILD: PASS\n"


def reply(body: str) -> str:
    return f"done\n<<<FILE Docs/Reports/verify-001.md>>>\n{body}<<<END>>>\n"


def agent(text: str, calls: list[list[str]]) -> RunAgent:
    def run(argv: Sequence[str], log: Path) -> int:
        calls.append(list(argv))
        log.write_text(json.dumps({"type": "result", "result": text}) + "\n", encoding="utf-8")
        return 0

    return run


def project(tmp_path: Path, report: str = REPORT) -> Path:
    (tmp_path / "Docs/Tasks").mkdir(parents=True)
    (tmp_path / "Docs/Reports").mkdir(parents=True)
    (tmp_path / "Docs/Tasks/001-popup.md").write_text(SPEC)
    (tmp_path / "Docs/Reports/001.md").write_text(report)
    return tmp_path


def test_proven_criteria_keep_green_and_the_report_is_saved(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    proof = "- C1 (visible): Proof: visual\n"
    out = run_verifier(root, "001", SETTINGS, MARKERS, agent(reply(proof), calls), verify_text=BUILD_OK)
    assert out.verdict == "GREEN" and out.note == "verifier: proven"
    assert (root / "Docs/Reports/verify-001.md").read_text() == proof
    report = (root / "Docs/Reports/001.md").read_text()
    assert "## Verifier\nverifier: proven (Docs/Reports/verify-001.md)" in report
    assert report.index("## Verifier") < report.index("Stats:")
    argv = calls[0]
    assert argv[argv.index("--model") + 1] == "sonnet" and argv[argv.index("--max-turns") + 1] == "9"
    assert "Bash(ue-run:*)" in " ".join(argv)
    brief = (root / "Docs/Reports/verify-brief-001.md").read_text()
    assert "Verifier brief for task 001" in brief and "the popup shows the score" in brief


def test_a_visible_criterion_without_proof_turns_green_into_red(tmp_path: Path) -> None:
    root = project(tmp_path)
    out = run_verifier(
        root, "001", SETTINGS, MARKERS, agent(reply("- C1 (visible): Proof: not checked\n"), []), verify_text=BUILD_OK
    )
    assert out.verdict == "RED" and out.note == "verifier: C1 not proven"


def test_a_red_job_with_a_good_build_gets_evidence_only(tmp_path: Path) -> None:
    root = project(tmp_path, REPORT.replace("GREEN", "RED"))
    calls: list[list[str]] = []
    out = run_verifier(
        root, "001", SETTINGS, MARKERS, agent(reply("- C1 (visible): Proof: visual\n"), calls), verify_text=BUILD_OK
    )
    assert out.verdict == "RED" and out.evidence
    assert "Evidence only (verdict unchanged)" in (root / "Docs/Reports/001.md").read_text()
    assert "Builder report" in (root / "Docs/Reports/verify-brief-001.md").read_text()


def test_nothing_runs_when_off_or_when_the_build_failed(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[list[str]] = []
    off = run_verifier(root, "001", VerifierSettings(), MARKERS, agent(reply(""), calls), verify_text=BUILD_OK)
    assert off.note == "verifier off" and off.verdict == "GREEN"
    (root / "Docs/Reports/001.md").write_text(REPORT.replace("GREEN", "RED"))
    skipped = run_verifier(root, "001", SETTINGS, MARKERS, agent(reply(""), calls), verify_text="BUILD: FAIL\n")
    assert skipped.note == "verifier skipped" and skipped.verdict == "RED"
    assert calls == []


def test_a_reply_without_the_report_block_is_unavailable_and_changes_nothing(tmp_path: Path) -> None:
    root = project(tmp_path)
    out = run_verifier(root, "001", SETTINGS, MARKERS, agent("no block here", []), verify_text=BUILD_OK)
    assert out.verdict == "GREEN" and out.soft and out.note == "verifier unavailable"
    assert "Verifier: unavailable" in (root / "Docs/Reports/verify-001.md").read_text()


STOP = VerifierSettings(
    enabled=True, command="ue-run", tool="ue-run", stop_args=("stop", "--now"), report="Docs/Reports/verify-{id}.md"
)


def test_the_program_is_stopped_after_the_verifier_even_without_a_report(tmp_path: Path) -> None:
    root = project(tmp_path)
    stops: list[list[str]] = []
    run_verifier(root, "001", STOP, MARKERS, agent("no block", []), verify_text=BUILD_OK, stop_program=stops.append)
    assert stops == [["ue-run", "stop", "--now"]]


def test_a_failing_stop_never_breaks_the_step_and_nothing_stops_when_skipped(tmp_path: Path) -> None:
    root = project(tmp_path)

    def boom(argv: list[str]) -> None:
        raise OSError("gone")

    out = run_verifier(
        root,
        "001",
        STOP,
        MARKERS,
        agent(reply("- C1 (visible): Proof: visual\n"), []),
        verify_text=BUILD_OK,
        stop_program=boom,
    )
    assert out.verdict == "GREEN"
    stops: list[list[str]] = []
    (root / "Docs/Reports/001.md").write_text(REPORT.replace("GREEN", "RED"))
    run_verifier(
        root, "001", STOP, MARKERS, agent(reply(""), []), verify_text="BUILD: FAIL\n", stop_program=stops.append
    )
    run_verifier(root, "001", VerifierSettings(), MARKERS, agent(reply(""), []), stop_program=stops.append)
    assert stops == []
