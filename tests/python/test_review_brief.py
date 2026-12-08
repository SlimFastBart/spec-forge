"""Scenario history, the review brief, prompt and arguments (DECISIONS 069).

Port of Merge-RunLines, Select-HistorySince, Format-ScenarioRuns, Format-ReviewAudit, New-ReviewBrief,
Get-ReviewPrompt and Get-ReviewArgs (core/review_lib.ps1)."""

from datetime import UTC, datetime

from spec_forge.review import (
    AuditRow,
    ReviewSettings,
    ScenarioRun,
    format_review_audit,
    format_scenario_runs,
    merge_run_lines,
    new_review_brief,
    review_args,
    review_audit,
    review_prompt,
    select_history_since,
)


def test_watcher_lines_are_merged_in_time_order() -> None:
    history = ["2026-12-03T10:00:00Z\tjump\tabc\tPASS\th\trunner"]
    runs = (
        "2026-12-03T09:00:00+00:00 base jump: SCENARIO FAIL jump extra\n"
        "2026-12-03T09:30:00+00:00 tip other: SCENARIO PASS other\n"
        "noise\n"
    )
    merged = merge_run_lines(history, runs, "jump")
    assert merged == ["2026-12-03T09:00:00Z\tjump\t-\tFAIL\twatcher", history[0]]


def test_history_since_keeps_lines_at_or_after_the_start() -> None:
    text = "2026-12-03T09:00:00Z\ta\n\n2026-12-03T11:00:00Z\tb\nnot a time\n"
    since = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
    assert select_history_since(text, since) == ["2026-12-03T11:00:00Z\tb"]
    assert select_history_since(text, None) == ["2026-12-03T09:00:00Z\ta", "2026-12-03T11:00:00Z\tb", "not a time"]


def test_scenario_runs_section() -> None:
    assert format_scenario_runs(None) == ""
    assert format_scenario_runs([]) == ""
    out = format_scenario_runs([ScenarioRun("jump", ["l1", "l2"], ["shots/a.png"]), ScenarioRun("run", [], [])])
    assert out.startswith("## Scenario runs (history since the job start, written by the runner)\n")
    assert "\n### jump\n```\nl1\nl2\n```\n- PNG: shots/a.png\n" in out
    assert "\n### run\nno history lines since the job start\n- PNG: none\n" in out


def test_audit_table() -> None:
    assert format_review_audit([]) == "Audit: no findings."
    rows = [AuditRow("hard", "scope", "a|b changed", why="not | named")]
    assert format_review_audit(rows) == (
        "| Level | Kind | Finding | Why |\n|---|---|---|---|\n| hard | scope | a/b changed | not / named |"
    )


def test_scope_rows_carry_their_reason_and_bookkeeping_its_files() -> None:
    spec = "# Task 010: T\nStatus: todo\n\n## Acceptance criteria\n\n1. x\n"
    rows = review_audit(
        spec,
        "Stats: 1\n| 1 | x | T | ok |\n",
        ["Other/a.cs", "Docs/Tracker.json"],
        "",
        "",
        ReviewSettings(enabled=True),
        planner_paths=("Docs/Tracker.json",),
    )
    scope = next(r for r in rows if r.kind == "scope")
    book = next(r for r in rows if r.kind == "bookkeeping")
    assert scope.why.startswith("modified existing file")
    assert book.files == ("Docs/Tracker.json",)


def test_the_brief_holds_the_skill_audit_diff_spec_and_report() -> None:
    brief = new_review_brief(
        num="010",
        spec_text="SPEC",
        report_text="REPORT",
        audit_rows=[],
        diff_stat="1 file",
        base="abc",
        reports_rel="Docs/Reports",
        skill="review",
    )
    assert brief.startswith("# Review brief for task 010\nLoad the review skill first")
    assert "Base commit: abc (git diff abc...HEAD)." in brief
    assert "the watcher saves it as Docs/Reports/review-010.md." in brief
    assert "Audit: no findings." in brief
    assert "## Diff stat\n```\n1 file\n```" in brief
    assert "## Spec\n```\nSPEC\n```" in brief and "## Report\n```\nREPORT\n```" in brief
    assert "Scenario required" not in brief


def test_the_brief_adds_scenario_and_bookkeeping_sections_when_they_apply() -> None:
    spec = "# Task 010: T\nStatus: todo   Scenario: required\n"
    rows = [AuditRow("soft", "bookkeeping", "bookkeeping files in the commit: 1", files=("Docs/Tracker.json",))]
    brief = new_review_brief(
        "010", spec, "R", rows, "d", "abc", reports_rel="Docs/Reports", base_note="base was guessed", head="task/010"
    )
    assert "Base commit: abc (git diff abc...task/010).\nbase was guessed" in brief
    assert "Scenario required (spec header): check that the scenario's expect steps" in brief
    assert (
        "## Bookkeeping files (planner and watcher writes, not the builder's; never a scope issue)\n- Docs/Tracker.json"
        in brief
    )


def test_prompt_and_arguments() -> None:
    prompt = review_prompt("010", "review", "Docs/Reports")
    assert "Docs/Reports/review-brief-010.md" in prompt and prompt.endswith("do not ask questions.")
    assert review_args(25, ["--x"]) == [
        "--allowedTools",
        "Read,Grep,Glob,Skill,Bash(git diff:*),Bash(git log:*),Bash(git show:*)",
        "--disallowedTools",
        "Edit,NotebookEdit,WebFetch,WebSearch",
        "--max-turns",
        "25",
        "--x",
    ]


def test_without_a_skill_name_the_reviewer_is_not_told_to_load_one() -> None:
    from spec_forge.review import review_prompt

    assert "skill" not in review_prompt("010", "", "Docs/Reports")
    assert "load the review skill and follow it" in review_prompt("010", "review", "Docs/Reports")
