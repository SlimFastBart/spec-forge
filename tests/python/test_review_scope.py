"""Review scope checks and the criteria audit rows (DECISIONS 067).

Port of Get-SpecPaths, Test-InScope, Test-ScopeAllowsRelated, Get-ScopeReason, Get-CriteriaAuditRows and
Test-BookkeepingPath (core/review_lib.ps1)."""

from pathlib import Path

from spec_forge import review
from spec_forge.review import (
    AuditRow,
    ReviewSettings,
    bookkeeping_path,
    criteria_audit_rows,
    in_scope,
    scope_allows_related,
    scope_reason,
    spec_paths,
)

SPEC = """# Task 010: T
Status: todo   Depends on: none   Model: sonnet   Profile: quick

## Scope

Touch Scripts/Player.cs and docs/readme.md. Related files in the same folder are fine.

## Acceptance criteria

1. the player moves
2. Owner: it feels right
3. the shot exists in shots/a.png
"""


def test_spec_paths_finds_paths_and_file_names() -> None:
    found = spec_paths("See Scripts/Player.cs, the file notes.md and docs/*.md.")
    assert {"Scripts/Player.cs", "notes.md", "docs/*.md"} <= set(found)


def test_in_scope_by_path_leaf_folder_glob_or_allowed_prefix() -> None:
    tokens = ["Scripts/Player.cs", "Data/", "docs/*.md", "Other.cs"]
    assert in_scope("Scripts/Player.cs", tokens, [])
    assert in_scope("x/Other.cs", tokens, [])
    assert in_scope("Data/a/b.json", tokens, [])
    assert in_scope("docs/readme.md", tokens, [])
    assert in_scope("Docs/Reports/r.md", [], ["Docs/Reports/"])
    assert not in_scope("Scripts/Enemy.cs", tokens, [])


def test_the_scope_section_can_allow_related_files() -> None:
    assert scope_allows_related(SPEC)
    assert not scope_allows_related(SPEC.replace("Related files in the same folder are fine.", ""))


def test_scope_reason_is_empty_when_a_file_is_fine() -> None:
    settings = ReviewSettings(enabled=True)
    tokens = spec_paths(SPEC)
    assert scope_reason("Scripts/Player.cs", tokens, settings, False, SPEC) == ""
    assert scope_reason("Scripts/Enemy.cs", tokens, settings, False, SPEC) == ""  # next to a named file
    assert scope_reason("Scripts/NewThing.cs", tokens, settings, True, SPEC) == ""  # new file under newPaths


def test_scope_reason_names_the_problem() -> None:
    settings = ReviewSettings(enabled=True)
    plain = SPEC.replace("Related files in the same folder are fine.", "")
    tokens = spec_paths(plain)
    assert scope_reason("Other/Thing.cs", tokens, settings, True, plain).startswith("new file outside")
    assert scope_reason("Other/Thing.cs", tokens, settings, False, plain).startswith("modified existing file")


def test_a_test_of_an_in_scope_file_is_in_scope() -> None:
    settings = ReviewSettings(enabled=True, test_dirs=("Tests/",))
    tokens = ["Scripts/Player.cs"]
    assert scope_reason("Tests/PlayerTests.cs", tokens, settings, False, "") == ""
    assert scope_reason("Tests/EnemyTests.cs", tokens, settings, False, "") != ""


def test_criteria_rows(tmp_path: Path) -> None:
    report = "| 1 | the player moves | PlayerTests | pass |\n"
    rows = criteria_audit_rows(SPEC, report, root=str(tmp_path))
    assert rows == [
        AuditRow("open", "criteria", "criterion 2 is for the owner's eyes: OPEN"),
        AuditRow("hard", "criteria", "criterion 3: required artifact missing: shots/a.png"),
    ]
    (tmp_path / "shots").mkdir()
    (tmp_path / "shots" / "a.png").write_bytes(b"x")
    assert criteria_audit_rows(SPEC, report, root=str(tmp_path)) == [
        AuditRow("open", "criteria", "criterion 2 is for the owner's eyes: OPEN")
    ]


def test_a_criterion_without_evidence_is_a_hard_row() -> None:
    spec = "## Acceptance criteria\n\n1. it works\n"
    assert criteria_audit_rows(spec, "") == [
        AuditRow("hard", "criteria", "criterion 1 has no test or evidence in the report")
    ]
    assert criteria_audit_rows(spec, "| 1 | it works | - | |\n")[0].level == "hard"
    assert criteria_audit_rows("no section", "") == []


def test_bookkeeping_paths_match_globs_across_folders() -> None:
    assert bookkeeping_path("Docs/Reports/a/b.md", ["Docs/Reports/**"])
    assert not bookkeeping_path("Scripts/a.cs", ["Docs/Reports/**"])
    assert not bookkeeping_path("x", [])


def test_a_criterion_naming_an_existing_fixture_file_is_not_a_missing_artifact(tmp_path: Path) -> None:
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "page.html").write_text("<p>x</p>", encoding="utf-8")
    spec = "## Acceptance criteria\n1. The parser reads page.html and returns one paragraph\n"
    report = "| 1 | the parser reads page.html | test_parser | pass |\n"
    assert criteria_audit_rows(spec, report, root=str(tmp_path)) == []


def test_a_criterion_naming_a_file_that_exists_nowhere_is_still_a_missing_artifact(tmp_path: Path) -> None:
    spec = "## Acceptance criteria\n1. The page is saved as out.html\n"
    rows = criteria_audit_rows(spec, "| 1 | saved | test | pass |\n", root=str(tmp_path))
    assert [(r.level, r.text) for r in rows] == [("hard", "criterion 1: required artifact missing: out.html")]


def test_a_dot_file_named_in_the_spec_is_in_scope() -> None:
    tokens = review.spec_paths("- `.gitignore`: add results/. Also `.env.example`, and use .5 of it. Not .NET ones...")
    assert ".gitignore" in tokens and ".env.example" in tokens
    assert ".5" not in tokens and "..." not in tokens
    assert review.in_scope(".gitignore", tokens, ())
    assert not review.in_scope(".dockerignore", tokens, ())
