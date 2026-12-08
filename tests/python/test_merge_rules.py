"""Merge rules, part 1: path kinds, commit selection, queue and union text (DECISIONS 088).

Port of the pure functions of core/merge_lib.ps1: Get-DefaultPathKinds, Get-PathKinds, Get-PathKindOf,
Get-MergeDataPaths, Get-MergePathKind, Merge-QueueText, Add-MissingQueueRows, Merge-UnionText, Select-CommitPaths and
Select-NarrowFiles. PowerShell's -like and -eq compare without case, so the matching here does too."""

import json
from pathlib import Path

from spec_forge.merge_rules import (
    DataRels,
    add_missing_queue_rows,
    default_path_kinds,
    like,
    merge_data_paths,
    merge_path_kind,
    merge_queue_text,
    merge_union_text,
    path_kind_of,
    read_path_kinds,
    select_commit_paths,
    select_narrow_files,
)

RELS = DataRels()


def test_like_is_a_case_insensitive_wildcard_match() -> None:
    assert like("Docs/Reports/042.md", "Docs/Reports/[0-9][0-9][0-9].md")
    assert like("DOCS/reports/x.log", "docs/Reports/*.log") and like("a/b/c.txt", "*c.txt") and like("ab", "a?")
    assert not like("Docs/Reports/42.md", "Docs/Reports/[0-9][0-9][0-9].md") and not like("a.txt", "a.md")


def test_the_default_path_kinds_follow_the_data_folders() -> None:
    kinds = default_path_kinds(RELS)
    assert kinds["ephemeral"][:2] == ["Docs/Reports/dirty-at-start-*.txt", "Docs/Reports/jobbase-*.txt"]
    assert "Docs/Index/*.tsv" in kinds["generated"] and "Docs/Knowledge/*" in kinds["generated"]
    assert kinds["union"][-2:] == ["Docs/Tests.md", "Docs/Reports/completed.txt"]
    assert kinds["data"] == [
        "Docs/Tasks/QUEUE.md",
        "Docs/Reports/[0-9][0-9][0-9].md",
        "Docs/Tasks/Tracker*",
        "Docs/Tasks/inbox/*",
    ]


def test_path_kinds_can_be_overridden_per_key_by_the_settings_file(tmp_path: Path) -> None:
    settings = tmp_path / "s.json"
    defaults = default_path_kinds(RELS)
    assert read_path_kinds(settings, defaults) == defaults
    settings.write_text(json.dumps({"path_kinds": {"union": ["a/*"], "other": ["x"], "data": None}}), encoding="utf-8")
    kinds = read_path_kinds(settings, defaults)
    assert kinds["union"] == ["a/*"] and kinds["data"] == defaults["data"] and "other" not in kinds
    settings.write_text("not json", encoding="utf-8")
    assert read_path_kinds(settings, defaults) == defaults


def test_the_kind_of_a_path_is_the_first_match_in_a_fixed_order() -> None:
    kinds = default_path_kinds(RELS)
    assert path_kind_of("Docs/Index/agent_notes.tsv", kinds) == "union"  # union before generated
    assert path_kind_of("Docs/Index/other.tsv", kinds) == "generated"
    assert path_kind_of("Docs/Reports/run-001.log", kinds) == "ephemeral"
    assert path_kind_of("Docs/Reports/001.md", kinds) == "data"
    assert path_kind_of("Scripts/Main.cs", kinds) == "" and path_kind_of("x", {}) == ""


def test_the_merge_data_paths_default_and_override(tmp_path: Path) -> None:
    settings = tmp_path / "s.json"
    default = merge_data_paths(settings, RELS)
    assert default == [
        "Docs/Tasks/QUEUE.md",
        "Docs/Tasks/inbox/*",
        "Docs/Reports/*",
        "Docs/Tasks/Tracker*",
        "Docs/Index/*.tsv",
    ]
    settings.write_text(json.dumps({"data_paths": ["a/*", 5]}), encoding="utf-8")
    assert merge_data_paths(settings, RELS) == ["a/*", "5"]
    settings.write_text(json.dumps({"data_paths": None}), encoding="utf-8")
    assert merge_data_paths(settings, RELS) == default


def test_a_conflicting_path_is_queue_task_data_or_code() -> None:
    patterns = merge_data_paths(Path("none.json"), RELS)
    assert merge_path_kind("Docs/Tasks/QUEUE.md", patterns, "042") == "queue"
    assert merge_path_kind("Docs/Reports/042.md", patterns, "042") == "task"
    assert merge_path_kind("Docs/Reports/screens/042/a.png", patterns, "042") == "task"
    assert merge_path_kind("Docs/Reports/run-042.log", patterns, "042") == "task"
    assert merge_path_kind("Docs/Reports/043.md", patterns, "042") == "data"
    assert merge_path_kind("Docs/Reports/notes-042.json", patterns, "042") == "task"
    assert merge_path_kind("Docs/Tasks/Tracker.json", patterns, "") == "data"
    assert merge_path_kind("Scripts/Main.cs", patterns, "042") == "code"


def test_the_queue_text_keeps_the_batch_rows_and_replaces_only_the_task_row() -> None:
    batch = "| 041 | a | done | GREEN | x |\r\n| 042 | b | todo |  |  |\r\n| 043 | c | todo |  |  |\n"
    task = "| 042 | b | done | GREEN | merged |\n| 041 | a | todo |  |  |\n| 040 | z | done | GREEN |  |\n"
    out = merge_queue_text(batch, task, ["042", "041", "040", "099"])
    assert out == (
        "| 041 | a | done | GREEN | x |\n| 042 | b | done | GREEN | merged |\n| 043 | c | todo |  |  |\n"
        "| 040 | z | done | GREEN |  |\n"
    )


def test_missing_queue_rows_are_appended_and_nothing_else_changes() -> None:
    text = "# Queue\n| 001 | a | done |  |  |\r\n"
    other = "| 001 | a | todo |  |  |\n| 002 | b | todo |  |  |\nnot a row\n"
    assert add_missing_queue_rows(text, other) == "# Queue\n| 001 | a | done |  |  |\n| 002 | b | todo |  |  |\n"
    assert add_missing_queue_rows(text, "") == "# Queue\n| 001 | a | done |  |  |\n"


def test_tsv_union_is_sorted_and_deduplicated() -> None:
    out = merge_union_text("b\t1\r\na\t2\r\n", "﻿a\t2\nc\t3\n\n", "Docs/Index/symbols.tsv")
    assert out == "a\t2\nb\t1\nc\t3\n" and merge_union_text("", "", "x.tsv") == "\n"


def test_completed_union_appends_the_missing_lines() -> None:
    assert merge_union_text("a\nb\n", "b\nc\nd\n", "Docs/Reports/completed.txt") == "a\nb\nc\nd\n"


def test_row_union_inserts_after_the_nearest_earlier_shared_line() -> None:
    ours = "| h |\n| a |\n| z |\n"
    theirs = "| h |\n| a |\n| b |\n| z |\n| y |\n"
    assert merge_union_text(ours, theirs, "Docs/Tests.md") == "| h |\n| a |\n| b |\n| z |\n| y |\n"
    assert merge_union_text("x\n", "", "Docs/Tests.md") == "x\n"


def select(dirty: list[str], **kwargs: object) -> tuple[list[str], dict[str, str]]:
    defaults: dict[str, object] = {
        "start": None,
        "current_hash": lambda p: "H",
        "planner": ["Art/", "Docs/Design/", "Docs/Tasks/"],
        "spec_text": "",
        "ephemeral": default_path_kinds(RELS)["ephemeral"],
        "num": "042",
        "tracked": [],
        "rels": RELS,
    }
    chosen = select_commit_paths(dirty, **{**defaults, **kwargs})  # type: ignore[arg-type]
    return chosen.add, {left.path: left.why for left in chosen.left}


def test_a_job_commits_its_own_files_and_leaves_watcher_and_planner_files() -> None:
    dirty = [
        "Scripts/Main.cs",
        "Docs/Tasks/QUEUE.md",
        "Docs/Tasks/Tracker.json",
        "Docs/Tasks/Tracker.log",
        "Docs/Reports/completed.txt",
        "Docs/Reports/run-042.log",
        "Tests/043-x.cs",
        "Tests/042-y.cs",
        "Art/a.png",
        "Docs/Design/d.md",
        "",
        "Docs/Reports/042.md",
    ]
    add, left = select(dirty)
    assert add == ["Scripts/Main.cs", "Tests/042-y.cs", "Docs/Reports/042.md"]
    assert left["Docs/Tasks/QUEUE.md"].startswith("watcher file") and left["Docs/Tasks/Tracker.json"].startswith(
        "dashboard file"
    )
    assert left["Docs/Tasks/Tracker.log"].startswith("dashboard file") and left[
        "Docs/Reports/completed.txt"
    ].startswith("dashboard file")
    assert left["Docs/Reports/run-042.log"] == "ephemeral job file (kept out of git)"
    assert left["Tests/043-x.cs"] == "test file of another task (task 043)"
    assert left["Art/a.png"] == "planner path" and left["Docs/Design/d.md"] == "planner path"


def test_a_planner_path_the_spec_names_is_committed() -> None:
    spec = "Scope: Art/a.png, the folder Docs/Design/ and notes.md"
    add, left = select(
        ["Art/a.png", "Art/b.png", "Docs/Design/x/y.md", "Docs/Tasks/notes.md", "Docs/Tasks/other.md"], spec_text=spec
    )
    assert add == ["Art/a.png", "Docs/Design/x/y.md", "Docs/Tasks/notes.md"]
    assert left == {"Art/b.png": "planner path", "Docs/Tasks/other.md": "planner path"}


def test_an_edit_of_a_tracked_test_file_of_another_number_is_the_jobs_change() -> None:
    add, left = select(["Tests/043-x.cs"], tracked=["Tests/043-x.cs"])
    assert add == ["Tests/043-x.cs"] and left == {}
    assert select(["Tests/043-x.cs"], num="")[0] == ["Tests/043-x.cs"]


def test_a_file_dirty_at_start_and_untouched_is_left() -> None:
    hashes = {"a.cs": "H1", "b.cs": "H2"}
    start = {"a.cs": "H1", "b.cs": "OLD", "gone.cs": "missing"}
    add, left = select(["a.cs", "b.cs", "c.cs"], start=start, current_hash=lambda p: hashes.get(p, "H"))
    assert add == ["b.cs", "c.cs"] and left == {"a.cs": "dirty at start, untouched"}
    assert select(["a.cs"], start={}, current_hash=lambda p: "H")[0] == ["a.cs"]


def test_narrow_files_are_owner_files_only_without_duplicates() -> None:
    kinds = default_path_kinds(RELS)
    committed = ["Scripts/A.cs", "Docs/Reports/001.md", "Docs/Index/x.tsv", "Scripts/A.cs", ""]
    dirty = ["Scripts/B.cs", "Docs/Reports/run-001.log", "Docs/Tests.md", "Scripts/B.cs"]
    assert select_narrow_files(committed, dirty, kinds) == ["Scripts/A.cs", "Scripts/B.cs"]
