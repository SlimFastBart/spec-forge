"""The scripted review audit and the scenario rows (DECISIONS 068).

Port of Get-ReviewAudit, Test-ScenarioRequired, Get-ScenarioAuditRows and Test-RedFirst (core/review_lib.ps1)."""

from spec_forge.review import (
    AuditRow,
    ReviewSettings,
    red_first,
    review_audit,
    scenario_audit_rows,
    scenario_required,
)

SPEC = """# Task 010: T
Status: todo   Depends on: none   Model: sonnet   Profile: quick

## Scope

Touch Scripts/Player.cs.

## Acceptance criteria

1. the player moves
"""
REPORT = "Verdict: GREEN\nVerify: PASS\nStats: 1 file\n\n| 1 | the player moves | PlayerTests | pass |\n"
SETTINGS = ReviewSettings(enabled=True, test_dirs=("Tests/",), words=("Acme",))
PLANNER = ("Docs/Tracker.json", "Docs/Tasks/QUEUE.md", "Docs/Tasks/drafts/**", "Docs/Reports/**")


def audit(
    files: list[str], diff: str = "", report: str = REPORT, added: list[str] | None = None, **kw: object
) -> list[AuditRow]:
    return review_audit(SPEC, report, files, diff, "", SETTINGS, planner_paths=PLANNER, added=added, **kw)  # type: ignore[arg-type]


def kinds(rows: list[AuditRow]) -> list[tuple[str, str]]:
    return [(row.level, row.kind) for row in rows]


def test_a_clean_job_has_no_rows() -> None:
    assert audit(["Scripts/Player.cs", "Docs/Tasks/010-t.md", "Docs/Reports/010.md"]) == []


def test_a_modified_file_outside_scope_is_hard_and_a_new_one_is_soft() -> None:
    rows = audit(["Other/Thing.cs", "Elsewhere/New.cs"], added=["Elsewhere/New.cs"])
    assert kinds(rows) == [("hard", "scope"), ("soft", "scope")]
    assert rows[0].text == "Other/Thing.cs changed outside the spec's scope"


def test_planner_files_are_bookkeeping_not_scope() -> None:
    rows = audit(["Scripts/Player.cs", "Docs/Tracker.json", "Docs/Reports/x/y.md"])
    assert kinds(rows) == [("soft", "bookkeeping")]
    assert rows[0].text == "bookkeeping files in the commit: 2"


def test_green_with_a_failed_verify_is_hard() -> None:
    rows = audit(["Scripts/Player.cs"], report=REPORT.replace("Verify: PASS", "Verify: FAIL"))
    assert ("hard", "verify") in kinds(rows)


def test_deleted_test_lines_and_missing_stats_are_soft() -> None:
    diff = "diff --git a/Tests/PlayerTests.cs b/Tests/PlayerTests.cs\n--- a/x\n+++ b/x\n-old line\n-another\n+new\n"
    rows = audit(["Scripts/Player.cs"], diff=diff, report=REPORT.replace("Stats: 1 file\n", ""))
    assert ("soft", "tests") in kinds(rows)
    assert ("soft", "claims") in kinds(rows)
    assert [r.text for r in rows if r.kind == "tests"] == [
        "Tests/PlayerTests.cs: 2 existing test line(s) changed or deleted"
    ]


def test_a_project_word_added_under_agent_is_hard_but_a_moved_line_is_not() -> None:
    added = "diff --git a/agent/core/x.ps1 b/agent/core/x.ps1\n+uses Acme here\n"
    assert audit(["Scripts/Player.cs"], diff=added)[-1] == AuditRow(
        "hard", "words", "agent/core/x.ps1 adds the project word 'Acme' under agent/"
    )
    moved = added + "-uses Acme here\n"
    assert audit(["Scripts/Player.cs"], diff=moved) == []


def test_scenario_required_reads_only_the_header() -> None:
    assert scenario_required("# T\nStatus: todo   Scenario: required\n")
    assert scenario_required("# T\nScenario: required\n")
    assert not scenario_required("# T\nStatus: todo\n\nbody Scenario: required\n")


def test_scenario_rows() -> None:
    spec = "# T\nStatus: todo   Scenario: required\n"
    assert scenario_audit_rows("# T\nStatus: todo\n", "", [], "") == []
    assert [r.text for r in scenario_audit_rows(spec, "", [], "")] == [
        "feature task without a scenario file",
        "no screenshot line",
    ]
    files = ["Tests/Scenarios/jump.json"]
    assert scenario_audit_rows(spec, "SCENARIO PASS jump\nshots/a.png", files, "")[0:] == []
    assert scenario_audit_rows(spec, "shots/a.png", files, "")[0].text == "scenario run not quoted"


def test_a_scenario_that_never_failed_is_hard() -> None:
    spec = "# T\nStatus: todo   Scenario: required\n"
    files = ["Tests/Scenarios/jump.json"]
    runs = {"jump": ["t\tjump\t-\tPASS"]}
    rows = scenario_audit_rows(spec, "SCENARIO PASS jump\nshots/a.png", files, "", runs=runs)
    assert rows == [AuditRow("hard", "scenario", "scenario jump never failed before it passed")]
    assert (
        scenario_audit_rows(
            spec, "SCENARIO PASS jump\nshots/a.png", files, "", runs={"jump": ["t\tjump\t-\tFAIL", "t\tjump\t-\tPASS"]}
        )
        == []
    )


def test_red_first_needs_a_fail_then_a_later_pass() -> None:
    assert red_first(["t\ti\t-\tFAIL", "t\ti\t-\tPASS"])
    assert not red_first(["t\ti\t-\tPASS", "t\ti\t-\tFAIL"])
    assert not red_first(["short", ""])
