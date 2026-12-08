"""The verifier step: settings, brief, arguments, verdict rule and report section (DECISIONS 071).

Port of Read-VerifierSettings, Get-VerifierPath, Get-VerifierModel, Get-VerifierArgs, New-VerifierBrief,
Get-VerifierPrompt, Get-VerifierMustCheck, Get-VerifierOutcome, Get-VerifierMode, Test-BuildPassed,
Get-VerifierModeOutcome and Set-VerifierSection (core/review_lib.ps1)."""

import json
from pathlib import Path

from spec_forge.verifier import (
    VerifierOutcome,
    VerifierSettings,
    build_passed,
    read_verifier_settings,
    set_verifier_section,
    verifier_args,
    verifier_brief,
    verifier_mode,
    verifier_mode_outcome,
    verifier_model,
    verifier_must_check,
    verifier_outcome,
    verifier_path,
    verifier_prompt,
)

SET = VerifierSettings(enabled=True, command="game-ctl", report="Docs/Reports/verify-{id}.md", max_shots=2)


def test_no_verifier_object_means_disabled(tmp_path: Path) -> None:
    assert read_verifier_settings(tmp_path / "none.json", "Docs/Reports").enabled is False
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"verifier": {}}), encoding="utf-8")
    settings = read_verifier_settings(path, "Docs/Reports")
    assert settings.enabled and (settings.turns, settings.max_shots, settings.skill) == (40, 8, "verify")
    assert settings.report == "Docs/Reports/verify-{id}.md"


def test_given_keys_replace_defaults(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    verifier = {
        "model": "opus",
        "turns": 5,
        "maxShots": 3,
        "command": "ctl",
        "stopArgs": ["--stop"],
        "plan": "p/{id}.md",
    }
    path.write_text(json.dumps({"verifier": verifier}), encoding="utf-8")
    settings = read_verifier_settings(path, "R")
    assert (settings.model, settings.turns, settings.max_shots, settings.command) == ("opus", 5, 3, "ctl")
    assert settings.stop_args == ("--stop",) and settings.plan == "p/{id}.md"


def test_path_model_args_and_prompt() -> None:
    assert verifier_path("a/verify-{id}.md", "010") == "a/verify-010.md"
    assert (
        verifier_model("haiku", "opus") == "opus"
        and verifier_model("haiku") == "haiku"
        and verifier_model("") == "sonnet"
    )
    assert verifier_args("010", SET, ["--x"]) == [
        "--allowedTools",
        "Read,Grep,Glob,Skill,Bash(game-ctl:*)",
        "--disallowedTools",
        "WebFetch,WebSearch",
        "--max-turns",
        "40",
        "--x",
    ]
    prompt = verifier_prompt("010", SET, "Docs/Reports")
    assert "Docs/Reports/verify-brief-010.md" in prompt and "Docs/Reports/verify-010.md as a file block" in prompt


def test_the_brief() -> None:
    brief = verifier_brief("010", " SPEC ", "", ["a.png", "b.png", "c.png"], SET, block_help="HELP")
    assert brief.startswith(
        "# Verifier brief for task 010\n\nLoad the verify skill and follow it. Program control: only `game-ctl ...`."
    )
    assert "HELP, each marker on its own line" in brief
    assert "## Scenario run PNGs\n- PNG: a.png\n- PNG: b.png\n\n" in brief and "c.png" not in brief
    assert (
        "## Test plan\n(none: every criterion about something on screen counts as must-check)\n\n## Spec\nSPEC\n"
        in brief
    )
    assert "Builder report" not in brief
    more = verifier_brief("010", "S", "PLAN", [], SET, "H", builder_report="RPT", attachment_lines="- pic.png: look")
    assert "## Scenario run PNGs\n(none)" in more and "## Attached pictures" in more and "- pic.png: look" in more
    assert "## Test plan\nPLAN" in more and "## Builder report" in more and more.endswith("RPT\n")


def test_must_check_numbers() -> None:
    assert verifier_must_check("x\nmust-check: 1, 3 and 12\n") == ["1", "3", "12"]
    assert verifier_must_check("nothing") == []


def test_outcome_rules() -> None:
    proven = "- C1 (visible): Proof: visual - ok\n- C2 (): Proof: data - ok\n"
    assert verifier_outcome("GREEN", proven) == VerifierOutcome("GREEN", "verifier: proven", False, [])
    bad = verifier_outcome("GREEN", "- C1 (visible): Proof: data - x\n")
    assert (bad.verdict, bad.note, bad.failed) == ("RED", "verifier: C1 not proven", ["C1"])
    must = verifier_outcome("GREEN", "- C2 (): Proof: not checked\n", ["2"])
    assert must.failed == ["C2"]
    assert verifier_outcome("NEEDS-EYES", "- C1 (visible, must): Proof: not checked").verdict == "NEEDS-EYES"


def test_unavailable_or_missing_reports_are_soft() -> None:
    for text in ("", "Verifier: unavailable (no report block in the reply)"):
        out = verifier_outcome("GREEN", text)
        assert (out.verdict, out.note, out.soft) == ("GREEN", "verifier unavailable", True)


def test_mode_and_build() -> None:
    assert verifier_mode("GREEN", False) == "gate" and verifier_mode("NEEDS-EYES", False) == "gate"
    assert verifier_mode("RED", True) == "evidence" and verifier_mode("NEEDS-ATTENTION", True) == "evidence"
    assert verifier_mode("RED", False) == "skip" and verifier_mode("REVIEW-FAIL", True) == "skip"
    assert build_passed("x\nBUILD: PASS\n") and not build_passed("BUILD: FAIL")


def test_evidence_mode_never_changes_the_verdict() -> None:
    out = verifier_mode_outcome("evidence", "RED", "- C1 (visible): Proof: data\n")
    assert out.verdict == "RED" and out.evidence is True and out.failed == ["C1"]
    assert verifier_mode_outcome("gate", "GREEN", "- C1 (visible): Proof: data\n").verdict == "RED"


def test_the_section_replaces_an_old_one_and_goes_before_stats() -> None:
    gate = VerifierOutcome("GREEN", "verifier: proven", False, [])
    out = set_verifier_section("# R\n\nStats: 1\n", gate, "verifier: proven", "p/v.md", "")
    assert out == "# R\n\n## Verifier\nverifier: proven (p/v.md)\n\nStats: 1\n"
    again = set_verifier_section(out, gate, "verifier: C1 not proven", "p/v.md", "")
    assert again.count("## Verifier") == 1 and "C1 not proven" in again


def test_the_evidence_section_lists_the_pngs_the_report_names() -> None:
    evidence = VerifierOutcome("RED", "verifier: proven", False, [], evidence=True)
    out = set_verifier_section("# R", evidence, "verifier: proven", "p/v.md", "see a/b.png and a/b.png and c.png")
    assert out == (
        "# R\n\n## Verifier\nEvidence only (verdict unchanged): verifier: proven (p/v.md)\n"
        "Screenshots:\n- a/b.png\n- c.png\n\n"
    )
    soft = VerifierOutcome("RED", "verifier unavailable", True, [], evidence=True)
    assert "Verifier: unavailable (p/v.md)" in set_verifier_section("# R", soft, "x", "p/v.md", "")


def test_a_blank_skill_means_no_skill_is_named_in_the_prompt_or_the_brief(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"verifier": {"command": "run-it", "skill": ""}}), encoding="utf-8")
    settings = read_verifier_settings(path, "Docs/Reports")
    assert settings.skill == ""
    assert "skill" not in verifier_prompt("012", settings, "Docs/Reports")
    assert "skill" not in verifier_brief("012", "spec", "", [], settings, "block help")
    default = VerifierSettings(enabled=True, command="run-it")
    assert "load the verify skill and follow it" in verifier_prompt("012", default, "Docs/Reports")
