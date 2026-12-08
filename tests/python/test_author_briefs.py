"""The test author's briefs, review section, file listing and move (DECISIONS 078).

Port of Get-LockedBriefBlock, Format-TestAuthorReview, Get-TestAuthorReviewText, Format-RevisionBrief,
New-TestAuthorBrief, Get-TestAuthorPrompt, Get-TestAuthorRunArgs, Get-TestAuthorFiles, Move-TestAuthorFiles and
Set-ReportSection (core/testauthor_lib.ps1)."""

import hashlib
from dataclasses import replace
from pathlib import Path

from spec_forge.file_blocks import FileMarkers
from spec_forge.review import AuditRow
from spec_forge.test_author import (
    AuthorSettings,
    RevisionInfo,
    author_brief,
    author_files,
    author_prompt,
    author_review_text,
    author_run_args,
    format_author_review,
    format_revision_brief,
    locked_brief_block,
    move_author_files,
    set_report_section,
)

SPEC = "# T\nStatus: todo   Scenario: required\n\nInterface: jump_started\n- hp_changed\n\nWatch `player.hp` here.\n"
SETTINGS = AuthorSettings(
    enabled=True,
    skill="testplan",
    steps="Docs/steps.json",
    examples=("Tests/Scenarios/ex.json",),
    write_globs=("Tests/Scenarios/{id}-*.json", "Docs/plan-{id}.md"),
    plan="Docs/plan-{id}.md",
    lock="Docs/lock-{id}.txt",
    runs="Docs/runs-{id}.txt",
    markers=FileMarkers(open="<<FILE {path}>>", end="<<END>>"),
)


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(text.encode())


def test_locked_block_needs_scenario_required() -> None:
    assert locked_brief_block("# T\nStatus: todo\n", "", "L") == ""


def test_locked_block_lists_files_interface_and_paths() -> None:
    text = locked_brief_block(SPEC, "h1\tT/a.json\nh2\tT/b.json\n", "Docs/lock-7.txt", "Objection: {sid} :: {reason}")
    assert text.startswith(
        "\n## LOCKED scenarios (written by the test author; sha256 in Docs/lock-7.txt)\n"
        "- LOCKED: T/a.json\n- LOCKED: T/b.json\n"
    )
    assert (
        "and add this exact line: `Objection: <scenario id> :: <what is wrong and the fix you propose>` "
        "(the watcher hands it back to the test author once)" in text
    )
    assert "never change or delete a locked file" in text and "Scenario revised once" not in text
    assert (
        "\n## Interface (state paths / events / steps you may add to the catalogue)\n- jump_started\n- hp_changed\n"
        in text
    )
    assert text.endswith(
        "State paths the spec names (the locked scenarios may read them; "
        "add the ones that do not exist yet): player.hp\n"
    )


def test_locked_block_none_and_revised() -> None:
    text = locked_brief_block(SPEC, "", "L")
    assert "- LOCKED: none (no test author run)\n" in text and "and add this exact line" not in text
    revised = locked_brief_block(SPEC, "a\tx\nrevision 1\nb\tx\n", "L")
    assert "Scenario revised once (revision 1) after a builder objection; changed: x. The earlier report is" in revised


def test_author_review_section() -> None:
    text = format_author_review("  | 1 | a |  ", [AuditRow("hard", "lock", "changed x")], 1, ["run 1", "run 2"])
    assert text == (
        "\n## Test author (task 222)\n"
        "Open every PNG of the Scenario runs section with Read and state what it shows.\n\n"
        "### Test plan\n| 1 | a |\n\n### Lock status\n- changed x\n\n"
        "### Watcher scenario runs\n```\nrun 1\nrun 2\n```\n"
    )
    bare = format_author_review("", [], 0, [])
    assert "(no test plan)" in bare and "no lock file" in bare and "### Watcher scenario runs\n(none)\n" in bare
    assert "lock intact: 2 locked scenario(s) unchanged" in format_author_review("p", [], 2, [])


def test_author_review_text_reads_the_job_files(tmp_path: Path) -> None:
    write(tmp_path, "T/a.json", "A")
    digest = hashlib.sha256(b"A").hexdigest()
    write(tmp_path, "Docs/lock-7.txt", f"{digest}\tT/a.json\n")
    write(tmp_path, "Docs/plan-7.md", "| 1 | a |\n")
    write(tmp_path, "Docs/runs-7.txt", "r1\n\nr2\n")
    text = author_review_text(tmp_path, "7", SETTINGS)
    assert "### Test plan\n| 1 | a |\n" in text and "lock intact: 1 locked scenario(s) unchanged" in text
    assert "```\nr1\nr2\n```" in text
    assert "(no test plan)" in author_review_text(tmp_path, "8", SETTINGS)


def test_revision_brief() -> None:
    text = format_revision_brief(
        "Objection: a :: slow", ["locked scenario a failed"], {"b.json": "B\n", "a.json": "A"}, "jobbase-7.txt"
    )
    assert text.startswith("\n## Revision (the builder objected to your locked scenario; one revision per task)\n")
    assert "The builder's objection:\n```\nObjection: a :: slow\n```\n" in text
    assert "Locked-scenario lines of the builder's report:\n```\nlocked scenario a failed\n```\n" in text
    assert text.index("Old scenario a.json:\n```\nA\n```\n") < text.index("Old scenario b.json:\n```\nB\n```\n")
    assert "(the commit in jobbase-7.txt)" in text and text.endswith("the owner then decides.\n")
    assert "```\n(none)\n```" in format_revision_brief("o", [], {}, "b")


def test_author_brief_rules_feedback_and_spec() -> None:
    text = author_brief("7", SPEC, SETTINGS)
    assert text.startswith("# Test author brief for task 7\n\nLoad the testplan skill first and follow it.")
    assert "`<<FILE <repo path>>>`, the file content, `<<END>>`" in text
    assert "Allowed paths: Tests/Scenarios/7-*.json, Docs/plan-7.md;" in text
    assert "Read the step catalogue Docs/steps.json and the examples Tests/Scenarios/ex.json." in text
    assert "of at most 30 s\n" in text and "Sent back" not in text
    assert text.endswith("\n## Spec\n" + SPEC.strip() + "\n")
    sent = author_brief("7", SPEC, SETTINGS, feedback="no id")
    assert (
        "\n## Sent back (your first run was rejected)\nno id\n\n"
        "Your answer: your answer MUST contain a corrected scenario file block." in sent
    )
    table = author_brief(
        "7", SPEC, SETTINGS, catalogue={"steps": [{"name": "wait", "params": [{"name": "s", "type": "number"}]}]}
    )
    assert (
        "## Steps and their parameters (from Docs/steps.json)\n"
        "`expect` filters use only the parameter names listed here (there is no `contains`).\n\n| step | parameters |"
        in table
    )
    revised = author_brief("7", SPEC, SETTINGS, revision=RevisionInfo("o", [], {}, "jobbase-7.txt"))
    assert "## Revision (the builder objected" in revised


def test_prompt_and_run_args() -> None:
    assert author_prompt("7", SETTINGS).startswith(
        "You are the test author of task 7 in this repo's automated workflow"
    )
    assert "Docs/Reports/testauthor-brief-7.md" in author_prompt("7", SETTINGS)
    assert author_run_args(["run", "{sid}", "--id={sid}"], "7-a") == ["run", "7-a", "--id=7-a"]


def test_author_files_and_move(tmp_path: Path) -> None:
    write(tmp_path, "Tests/Scenarios/7-b.json", "B")
    write(tmp_path, "Tests/Scenarios/7-a.json", "A")
    write(tmp_path, "Tests/Scenarios/8-a.json", "other task")
    write(tmp_path, "Docs/plan-7.md", "plan")
    assert author_files(tmp_path, "7", SETTINGS) == ["Tests/Scenarios/7-a.json", "Tests/Scenarios/7-b.json"]
    moved = move_author_files(tmp_path, "7", SETTINGS, "Tests", tmp_path / "Docs/Reports")
    assert moved == ["Tests/Scenarios/7-a.json", "Tests/Scenarios/7-b.json"]
    assert not (tmp_path / "Tests/Scenarios/7-a.json").exists() and (tmp_path / "Tests/Scenarios/8-a.json").exists()
    assert (tmp_path / "Docs/Reports/testauthor-stopped-7/Tests/Scenarios/7-a.json").read_text(encoding="utf-8") == "A"
    assert (tmp_path / "Docs/plan-7.md").exists()
    assert move_author_files(tmp_path, "7", replace(SETTINGS, write_globs=()), "Tests", tmp_path / "r") == []


def test_set_report_section() -> None:
    report = "# R\n\nbody\n\nStats: 3\n"
    out = set_report_section(report, "Verifier", "ok")
    assert out == "# R\n\nbody\n\n## Verifier\nok\n\nStats: 3\n"
    assert set_report_section(out, "Verifier", "again") == "# R\n\nbody\n\n## Verifier\nagain\n\nStats: 3\n"
    assert set_report_section("# R\n", "X", "y") == "# R\n\n## X\ny\n\n"
