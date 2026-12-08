"""The job base record, scenario runs from files and the audit inputs of a finished job (DECISIONS 079).

Port of Save-JobBase, Get-JobBase, Get-ScenarioRuns, Get-JobReviewInput and Get-JobAuditText (core/review_lib.ps1)."""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from spec_forge.job_review import (
    JobBase,
    job_audit_text,
    job_base,
    job_review_input,
    save_job_base,
    scenario_runs,
)
from spec_forge.review import ReviewSettings
from spec_forge.test_author import AuthorSettings

SPEC = "# T\nStatus: todo\n\n## Acceptance criteria\n\n1. it jumps\n"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(text.encode())


def make_repo(root: Path) -> tuple[str, str]:
    git(root, "init", "-q", "-b", "main")
    write(root, "Docs/Tasks/7-jump.md", SPEC)
    write(root, "Docs/Reports/7.md", "report text\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    base = git(root, "rev-parse", "HEAD")
    write(root, "Tests/Scenarios/7-a.json", "{}\n")
    write(root, "Scripts/a.cs", "x\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "work")
    return base, git(root, "rev-parse", "HEAD")


def test_save_and_read_the_job_base(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    reports.mkdir(parents=True)
    save_job_base(reports, "7", "")
    assert not (reports / "jobbase-7.txt").exists()
    save_job_base(reports, "7", " abc1234 \n")
    assert (reports / "jobbase-7.txt").read_text(encoding="utf-8") == "abc1234\n"
    assert job_base(tmp_path, "7", "HEAD", "", "Docs/Reports") == JobBase("abc1234", "")


def test_without_a_record_the_base_is_the_merge_base(tmp_path: Path) -> None:
    base, head = make_repo(tmp_path)
    found = job_base(tmp_path, "7", head, "main", "Docs/Reports")
    assert found.sha == head
    assert (
        found.note
        == f"No job base record (Docs/Reports/jobbase-7.txt): the base is the merge-base of {head} with main."
    )
    none = job_base(tmp_path, "7", head, "", "Docs/Reports")
    assert none.sha == "" and none.note.endswith("with no batch branch.")
    (tmp_path / "Docs/Reports/jobbase-7.txt").write_text("not a sha\n", encoding="utf-8")
    assert job_base(tmp_path, "7", head, "main", "Docs/Reports").note.startswith("No job base record")
    assert base != head


def test_scenario_runs_need_a_history_setting(tmp_path: Path) -> None:
    assert scenario_runs(tmp_path, "7", ["Tests/Scenarios/7-a.json"], ReviewSettings(), AuthorSettings()) is None


def test_scenario_runs_read_history_pngs_and_the_watcher_runs(tmp_path: Path) -> None:
    settings = ReviewSettings(scenario_history="Docs/Hist/{id}.tsv", scenario_shots="Docs/Shots/{id}/")
    author = AuthorSettings(runs="Docs/runs-{id}.txt")
    write(tmp_path, "Docs/Reports/jobbase-7.txt", "abc1234\n")
    start = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    os.utime(tmp_path / "Docs/Reports/jobbase-7.txt", (start.timestamp(), start.timestamp()))
    write(
        tmp_path,
        "Docs/Hist/7-a.tsv",
        "2026-01-01T11:00:00Z\t7-a\t-\tFAIL\trunner\n2026-01-01T13:00:00Z\t7-a\t-\tPASS\trunner\n",
    )
    write(tmp_path, "Docs/runs-7.txt", "2026-01-01T12:30:00Z tip 7-a: SCENARIO PASS 7-a steps 3/3\n")
    write(tmp_path, "Docs/Shots/7-a/old.png", "o")
    write(tmp_path, "Docs/Shots/7-a/new.png", "n")
    os.utime(tmp_path / "Docs/Shots/7-a/old.png", (start.timestamp() - 3600, start.timestamp() - 3600))
    os.utime(tmp_path / "Docs/Shots/7-a/new.png", (start.timestamp() + 3600, start.timestamp() + 3600))
    files = ["Tests/Scenarios/7-a.json", "Scripts/a.cs", ""]
    runs = scenario_runs(tmp_path, "7", files, settings, author, reports_rel="Docs/Reports")
    assert runs is not None and runs.since == start
    assert [item.id for item in runs.items] == ["7-a"]
    item = runs.items[0]
    assert item.pngs == ["Docs/Shots/7-a/new.png"]
    assert (
        len(item.lines) == 2
        and any("watcher" in line for line in item.lines)
        and not any("11:00" in x for x in item.lines)
    )
    assert runs.history() == {"7-a": item.lines}


def test_scenario_runs_without_a_job_base_keep_every_line(tmp_path: Path) -> None:
    settings = ReviewSettings(scenario_history="H/{id}.tsv", scenario_glob="**/S/*.json")
    write(tmp_path, "H/1.tsv", "2020-01-01T00:00:00Z\t1\t-\tFAIL\trunner\n")
    runs = scenario_runs(tmp_path, "7", ["x/S/1.json", "x/T/2.json"], settings, AuthorSettings())
    assert runs is not None and runs.since is None
    assert [(i.id, len(i.lines), i.pngs) for i in runs.items] == [("1", 1, [])]


def test_review_input_collects_the_diff_of_a_job(tmp_path: Path) -> None:
    base, head = make_repo(tmp_path)
    write(tmp_path, "Docs/Tests.md", "tests doc\n")
    settings = ReviewSettings(tests_doc="Docs/Tests.md")
    found = job_review_input(tmp_path, "7", base, head, settings, AuthorSettings())
    assert found.files == ["Scripts/a.cs", "Tests/Scenarios/7-a.json"]
    assert found.added == ["Scripts/a.cs", "Tests/Scenarios/7-a.json"]
    assert found.spec == SPEC and found.report == "report text\n" and found.tests_doc == "tests doc\n"
    assert "+++ b/Scripts/a.cs" in found.diff and "2 files changed" in found.stat
    assert found.runs is None and found.root == str(tmp_path)


def test_review_input_without_files_is_empty(tmp_path: Path) -> None:
    base, head = make_repo(tmp_path)
    found = job_review_input(tmp_path, "9", base, head, ReviewSettings(), AuthorSettings())
    assert found.spec == "" and found.report == "" and found.tests_doc == ""


def test_audit_text_is_a_table_or_the_clean_line(tmp_path: Path) -> None:
    base, head = make_repo(tmp_path)
    text = job_audit_text(tmp_path, "7", base, head, ReviewSettings(), AuthorSettings())
    assert text.startswith("| Level | Kind | Finding | Why |") or text == "Audit: no findings."


def test_git_lines_survive_bytes_that_are_not_text(tmp_path: Path) -> None:
    """A diff with a byte that is not valid UTF-8 used to leave stdout empty and crash the review (DECISIONS 143)."""
    import subprocess

    from spec_forge.job_review import git_lines

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    (tmp_path / "a.txt").write_bytes(b"first\n")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    (tmp_path / "a.txt").write_bytes(b"caf\xe9 second\n")
    got = git_lines(tmp_path, "diff")
    assert any("second" in line for line in got)
