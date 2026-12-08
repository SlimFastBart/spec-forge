"""Task numbers: the next free number, numbering problems, and the job file (DECISIONS 042).

Port of Get-NextTaskNumber, Get-NumberingProblems (core/dispatch_lib.ps1, core/dispatch_lib.ps1 New-JobFile).
"""

from pathlib import Path

from spec_forge.numbering import create_job_file, next_task_number, numbering_problems


def project(tmp_path: Path) -> dict[str, Path]:
    tasks = tmp_path / "Tasks"
    reports = tmp_path / "Reports"
    inbox = tasks / "inbox"
    for folder in (tasks, reports, inbox / "done"):
        folder.mkdir(parents=True)
    queue = tasks / "QUEUE.md"
    queue.write_text(
        "| Num | File | Status | Verdict | Note |\n|-----|------|--------|---------|------|\n", encoding="utf-8"
    )
    return {"tasks": tasks, "reports": reports, "inbox": inbox, "queue": queue}


def test_the_next_number_follows_the_highest_seen_anywhere(tmp_path: Path) -> None:
    p = project(tmp_path)
    (p["tasks"] / "004-a.md").write_text("x", encoding="utf-8")
    (p["reports"] / "007.md").write_text("x", encoding="utf-8")
    (p["inbox"] / "done" / "009-20261201.consumed").write_text("x", encoding="utf-8")
    p["queue"].write_text(
        p["queue"].read_text(encoding="utf-8") + "| 011 | 011-z.md | done | GREEN |  |\n", encoding="utf-8"
    )
    assert next_task_number(p["tasks"], p["reports"], p["queue"]) == "012"


def test_an_empty_project_starts_at_001(tmp_path: Path) -> None:
    p = project(tmp_path)
    assert next_task_number(p["tasks"], p["reports"], p["queue"]) == "001"


def test_a_name_with_four_digits_is_not_a_task_number(tmp_path: Path) -> None:
    p = project(tmp_path)
    (p["tasks"] / "2026-notes.md").write_text("x", encoding="utf-8")
    assert next_task_number(p["tasks"], p["reports"], p["queue"]) == "001"


def test_a_spec_without_a_queue_row_is_a_problem(tmp_path: Path) -> None:
    p = project(tmp_path)
    (p["tasks"] / "005-new.md").write_text("Status: todo\n", encoding="utf-8")
    assert numbering_problems(p["tasks"], p["queue"]) == ["spec without a QUEUE row: 005-new.md"]


def test_two_specs_with_one_number_are_a_problem(tmp_path: Path) -> None:
    p = project(tmp_path)
    p["queue"].write_text(
        p["queue"].read_text(encoding="utf-8") + "| 005 | 005-a.md | todo |  |  |\n| 005 | 005-b.md | todo |  |  |\n",
        encoding="utf-8",
    )
    (p["tasks"] / "005-a.md").write_text("Status: todo\n", encoding="utf-8")
    (p["tasks"] / "005-b.md").write_text("Status: todo\n", encoding="utf-8")
    assert numbering_problems(p["tasks"], p["queue"]) == ["two spec files with number 005: 005-a.md, 005-b.md"]


def test_a_superseded_spec_needs_no_queue_row(tmp_path: Path) -> None:
    p = project(tmp_path)
    (p["tasks"] / "006-old.md").write_text("Status: superseded\n", encoding="utf-8")
    assert numbering_problems(p["tasks"], p["queue"]) == []


def test_the_job_file_is_created_once_and_left_alone_after(tmp_path: Path) -> None:
    p = project(tmp_path)
    run = create_job_file(p["inbox"], "012")
    assert run == p["inbox"] / "012.run" and run.exists()
    run.write_text("keep", encoding="utf-8")
    create_job_file(p["inbox"], "012")
    assert run.read_text(encoding="utf-8") == "keep"
