"""Housekeeping, part 1: whitelist, scratch moves, merge attention, planner file guard, retention and rotation
(DECISIONS 085).

Port of the pure and file-level parts of core/housekeeping_lib.ps1 (ConvertTo-HkGlobRegex, the whitelist,
Format-TopDirs, Get-ScratchMoves, Test-RecentlyWritten, Get-PlannerRetryWait, Set-MergeAttentionLines,
Update-MergeAttention, Save-PlannerFiles, Restore-PlannerFiles, Get-DirtyPlannerFiles, Write-HkLog, Get-PerJobNumber,
Get-RetentionMoves, Test-LogRotation, Get-ArchiveDir, Get-ReportFolderStats, Invoke-ReportRetention)."""

import json
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from spec_forge.housekeeping import (
    HK_JUNK,
    archive_dir,
    build_whitelist,
    dirty_planner_files,
    format_top_dirs,
    hk_glob_regex,
    log_rotation_needed,
    merge_attention_lines,
    per_job_number,
    planner_retry_wait,
    recently_written,
    report_folder_stats,
    report_retention,
    restore_planner_files,
    retention_moves,
    save_planner_files,
    scratch_moves,
    update_merge_attention,
    write_hk_log,
)

NOW = datetime(2026, 3, 5, 12, 0, 0)


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(path: Path, text: str, when: datetime | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    if when:
        os.utime(path, (when.timestamp(), when.timestamp()))


def whitelist() -> list[str]:
    return build_whitelist(
        tasks_rel="Docs/Tasks",
        reports_rel="Docs/Reports",
        index_rel="Docs/Index",
        tracker_rel="Docs/Tasks/Tracker.json",
        knowledge_rel="Docs/Knowledge",
        ignore_globs=["Scripts/**/*.cs.uid", "Other/*.txt"],
        extra=["^Tools/[^/]+\\.(ps1|bat)$"],
    )


def allowed(path: str) -> bool:
    return any(re.search(pattern, path) for pattern in whitelist())


def test_glob_regex() -> None:
    assert hk_glob_regex("Scripts/**/*.cs.uid") == r"^Scripts/(.+/)?[^/]*\.cs\.uid$"
    assert re.match(hk_glob_regex("Scripts/**/*.cs.uid"), "Scripts/a/b/X.cs.uid")
    assert re.match(hk_glob_regex("Scripts/**/*.cs.uid"), "Scripts/X.cs.uid")
    assert not re.match(hk_glob_regex("a/*.txt"), "a/b/c.txt")


def test_whitelist_names_the_data_files_only() -> None:
    yes = [
        "Docs/Tasks/042-x.md",
        "Docs/Reports/042.md",
        "Docs/Index/files.json",
        "Docs/Tasks/Tracker.json",
        "Docs/Tasks/Tracker.log",
        "Docs/Knowledge/board.md",
        "Docs/Tasks/drafts/a/b.md",
        "Docs/Reports/owner_verdicts.txt",
        "Docs/Reports/bot_metrics.json",
        "Scripts/Systems/Foo.cs.uid",
        "Tools/x.ps1",
    ]
    no = ["Docs/Tasks/sub/x.md", "Docs/Reports/run-042.log", "Scripts/Foo.cs", "Docs/Knowledge/a/b.md", "Other/a/b.txt"]
    assert all(allowed(p) for p in yes) and not any(allowed(p) for p in no)
    assert re.search(HK_JUNK, "a/bin/x.dll") and re.search(HK_JUNK, "x.tmp") and not re.search(HK_JUNK, "a/bind/x")


def test_top_dirs_and_scratch_moves() -> None:
    assert format_top_dirs({"b": 2, "a": 2, "c": 9, "d": 1}) == "c 9, a 2, b 2"
    files = ["Tools/one.ps1", "Tools/Keep.BAT", "Tools/sub/x.ps1", "Tools/notes.md", "Tools/tracked.ps1", "Docs/a.ps1"]
    assert scratch_moves(files, ["keep.bat"], ["Tools/tracked.ps1"]) == ["Tools/one.ps1"]


def test_recent_write_only_counts_for_the_drafts_lane(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    draft = tmp_path / "Docs/Tasks/drafts/a.md"
    plain = tmp_path / "Docs/Tasks/QUEUE.md"
    write(draft, "x", NOW - timedelta(seconds=1))
    write(plain, "x", NOW - timedelta(seconds=1))
    assert recently_written(reports, draft, now=NOW) is False  # no drafts lane status file
    write(reports / "agent_status_drafts.txt", "RUNNING")
    assert recently_written(reports, draft, now=NOW) is True
    assert recently_written(reports, plain, now=NOW) is False
    write(draft, "x", NOW - timedelta(seconds=30))
    assert recently_written(reports, draft, now=NOW) is False
    assert recently_written(reports, tmp_path / "Docs/Tasks/drafts/none.md", now=NOW) is False


def test_retry_wait() -> None:
    assert planner_retry_wait({"a": "open by another writer"}) == 1
    assert planner_retry_wait({"a": "open by another writer", "b": "recent write"}) == 5
    assert planner_retry_wait({}) == 1


def test_merge_attention_lines() -> None:
    lines = ["Tree not clean: x", "task 042 not merged to auto: old", "", "task 043 not merged to auto: keep"]
    assert merge_attention_lines(lines, "042", True, "") == ["Tree not clean: x", "task 043 not merged to auto: keep"]
    assert merge_attention_lines(lines, "042", False, "why")[-1] == "task 042 not merged to auto: why"
    assert merge_attention_lines([], "042", False, "")[-1] == "task 042 not merged to auto: see housekeeping.log"


def make_repo(root: Path) -> None:
    git(root, "init", "-q", "-b", "main")
    write(root / "Docs/Tasks/a.md", "v1\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "branch", "auto/b")
    git(root, "checkout", "-q", "-b", "task/042-x")
    write(root / "f.txt", "work\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "work")


def test_unmerged_task_branch_writes_an_attention_line(tmp_path: Path) -> None:
    make_repo(tmp_path)
    reports = tmp_path / "Docs/Reports"
    write(reports / "needs_attention.txt", "Tree not clean: dirty files\n")
    assert update_merge_attention(tmp_path, "042", "Docs/Reports", ["auto/b"], "now") is False
    text = (reports / "needs_attention.txt").read_text(encoding="utf-8").splitlines()
    assert text == ["Tree not clean: dirty files", "task 042 not merged to auto: dirty files"]
    git(tmp_path, "checkout", "-q", "auto/b")
    git(tmp_path, "merge", "-q", "--ff-only", "task/042-x")
    assert update_merge_attention(tmp_path, "042", "Docs/Reports", ["auto/b"], "now") is True
    assert (reports / "needs_attention.txt").read_text(encoding="utf-8").splitlines() == ["Tree not clean: dirty files"]


def test_attention_reason_falls_back_to_the_housekeeping_log(tmp_path: Path) -> None:
    make_repo(tmp_path)
    reports = tmp_path / "Docs/Reports"
    write(reports / "housekeeping.log", "2026-03-05T11:00:00 ok\n2026-03-05T11:01:00 switch to auto/b failed: busy\n")
    assert update_merge_attention(tmp_path, "042", "Docs/Reports", ["auto/b"], "now") is False
    assert (reports / "needs_attention.txt").read_text(
        encoding="utf-8"
    ) == "task 042 not merged to auto: switch to auto/b failed: busy\n"


def test_on_complete_and_missing_branches_are_never_attention(tmp_path: Path) -> None:
    make_repo(tmp_path)
    assert update_merge_attention(tmp_path, "042", "Docs/Reports", ["auto/b"], "on-complete") is True
    assert (tmp_path / "Docs/Reports/needs_attention.txt").read_text(encoding="utf-8") == ""
    assert update_merge_attention(tmp_path, "099", "Docs/Reports", ["auto/b"], "now") is True
    assert update_merge_attention(tmp_path, "042", "Docs/Reports", [], "now") is True


def test_the_log_line_has_a_time_and_dry_runs_write_nothing(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    write_hk_log(reports, "committed 2 files", now=NOW)
    write_hk_log(reports, "would delete x", dry=True, now=NOW)
    assert (reports / "housekeeping.log").read_text(encoding="utf-8") == "2026-03-05T12:00:00 committed 2 files\n"


def test_dirty_planner_files_lists_only_whitelisted_paths(tmp_path: Path) -> None:
    make_repo(tmp_path)
    write(tmp_path / "Docs/Tasks/new.md", "n\n")
    write(tmp_path / "Docs/Tasks/a.md", "changed\n")
    write(tmp_path / "src/x.cs", "x\n")
    assert sorted(dirty_planner_files(tmp_path, whitelist())) == ["Docs/Tasks/a.md", "Docs/Tasks/new.md"]


def test_planner_files_are_restored_after_a_switch(tmp_path: Path) -> None:
    make_repo(tmp_path)
    reports = tmp_path / "Docs/Reports"
    files = ["Docs/Tasks/a.md", "Docs/Tasks/gone.md", "Docs/Tasks/crlf.md", "Docs/Tasks/new.md", "Docs/Tasks/none.md"]
    write(tmp_path / "Docs/Tasks/a.md", "planner copy\n")
    write(tmp_path / "Docs/Tasks/gone.md", "gone\n")
    write(tmp_path / "Docs/Tasks/crlf.md", "a\r\nb\r\n")
    write(tmp_path / "Docs/Tasks/new.md", "mine\n")
    saved = save_planner_files(tmp_path, files)
    assert saved["Docs/Tasks/none.md"] is None and saved["Docs/Tasks/a.md"] == b"planner copy\n"
    git(tmp_path, "checkout", "--", "Docs/Tasks/a.md")  # an older copy came back
    (tmp_path / "Docs/Tasks/gone.md").unlink()  # vanished
    write(tmp_path / "Docs/Tasks/crlf.md", "a\nb\n")  # only line endings differ
    write(tmp_path / "Docs/Tasks/new.md", "outside writer\n")  # newer copy of an untracked file
    changed = restore_planner_files(tmp_path, saved, reports, now=NOW)
    assert sorted(changed) == ["Docs/Tasks/a.md", "Docs/Tasks/gone.md", "Docs/Tasks/new.md"]
    assert (tmp_path / "Docs/Tasks/a.md").read_bytes() == b"planner copy\n"
    assert (tmp_path / "Docs/Tasks/gone.md").read_bytes() == b"gone\n"
    assert (tmp_path / "Docs/Tasks/crlf.md").read_bytes() == b"a\r\nb\r\n"


def test_a_file_that_differs_from_head_is_kept_and_logged(tmp_path: Path) -> None:
    make_repo(tmp_path)
    reports = tmp_path / "Docs/Reports"
    saved = save_planner_files(tmp_path, ["Docs/Tasks/a.md"])
    write(tmp_path / "Docs/Tasks/a.md", "outside writer\n")
    assert restore_planner_files(tmp_path, saved, reports, now=NOW) == []
    assert (tmp_path / "Docs/Tasks/a.md").read_bytes() == b"outside writer\n"
    log = (reports / "housekeeping.log").read_text(encoding="utf-8")
    assert log == "2026-03-05T12:00:00 Docs/Tasks/a.md changed by an outside writer during the switch: its copy kept\n"


def test_per_job_numbers_and_retention() -> None:
    names = {
        "run-001.log": "001",
        "brief-002.md": "002",
        "jobbase-003.txt": "003",
        "dirty-at-start-004.txt": "004",
        "review-005.md": "005",
        "review-gate-006.json": "006",
        "run-batch.log": "",
        "42.md": "",
        "run-0001.log": "",
    }
    assert {n: per_job_number(n) for n in names} == names
    files = [f"run-{n:03d}.log" for n in range(1, 8)] + ["run-batch.log", "keepme.md"]
    assert retention_moves(files, [], keep=3, running="") == [
        "run-001.log",
        "run-002.log",
        "run-003.log",
        "run-004.log",
    ]
    assert retention_moves(files, ["RUN-001.log"], keep=3, running="002") == ["run-003.log", "run-004.log"]


def test_log_rotation_limits() -> None:
    mb = 1024 * 1024
    assert log_rotation_needed("run-batch.log", 5 * mb + 1) and not log_rotation_needed("run-batch.log", 5 * mb)
    assert log_rotation_needed("other.log", 20 * mb + 1) and not log_rotation_needed("other.log", 6 * mb)
    assert not log_rotation_needed("big.md", 99 * mb)


def test_archive_dir_defaults_and_settings(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    settings = tmp_path / "settings.json"
    assert archive_dir(root, settings) == tmp_path / "_reports_archive"
    settings.write_text(json.dumps({"archiveDir": "../elsewhere"}), encoding="utf-8")
    assert archive_dir(root, settings) == tmp_path / "elsewhere"
    settings.write_text(json.dumps({"archiveDir": str(tmp_path / "abs")}), encoding="utf-8")
    assert archive_dir(root, settings) == tmp_path / "abs"
    settings.write_text(json.dumps({"archiveDir": "inside/repo"}), encoding="utf-8")
    assert archive_dir(root, settings) == tmp_path / "_reports_archive"
    settings.write_text("not json", encoding="utf-8")
    assert archive_dir(root, settings) == tmp_path / "_reports_archive"


def test_report_folder_stats(tmp_path: Path) -> None:
    reports = tmp_path / "r"
    write(reports / "a.txt", "x" * 1024)
    write(reports / "sub/b.txt", "y" * 1024)
    stats = report_folder_stats(reports)
    assert (stats.files, stats.bytes, stats.line) == (2, 2048, "reports folder: 2 files, 0 MB")
    assert report_folder_stats(tmp_path / "none").files == 0


def test_retention_archives_old_untracked_job_files(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    reports = tmp_path / "Docs/Reports"
    old = NOW - timedelta(hours=2)
    for number in ("001", "002", "003"):
        write(reports / f"run-{number}.log", number, old)
    write(reports / "brief-001.md", "tracked", old)
    git(tmp_path, "add", "Docs/Reports/brief-001.md")
    write(reports / "run-004.log", "new", NOW - timedelta(seconds=10))
    archive = tmp_path.parent / (tmp_path.name + "_archive")
    result = report_retention(tmp_path, "Docs/Reports", archive, running="", keep=2, now=NOW)
    assert (result.moved, result.rotated) == (2, 0)
    assert sorted(p.name for p in archive.iterdir()) == ["run-001.log", "run-002.log"]
    assert (
        (reports / "brief-001.md").exists()
        and (reports / "run-003.log").exists()
        and (reports / "run-004.log").exists()
    )
    assert "archive: 2 file(s) moved, 0 log(s) rotated to" in (reports / "housekeeping.log").read_text(encoding="utf-8")


def test_retention_never_moves_when_git_cannot_list_tracked_files(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    write(reports / "run-001.log", "x", NOW - timedelta(hours=3))
    write(reports / "run-002.log", "x", NOW - timedelta(hours=3))
    archive = tmp_path / "arch"
    result = report_retention(tmp_path, "Docs/Reports", archive, keep=1, now=NOW)
    assert result.moved == 0 and (reports / "run-001.log").exists()
    assert "archive skipped: git ls-files failed, nothing archived" in (reports / "housekeeping.log").read_text(
        encoding="utf-8"
    )


def test_a_big_log_is_rotated_keeping_the_tail(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    reports = tmp_path / "Docs/Reports"
    lines = "".join(f"line {i:04d}\n" for i in range(100))
    write(reports / "run-batch.log", lines, NOW - timedelta(hours=1))
    write(reports / "run-009.log", lines, NOW - timedelta(hours=1))
    archive = tmp_path / "arch"
    result = report_retention(
        tmp_path,
        "Docs/Reports",
        archive,
        running="009",
        archive_old=False,
        now=NOW,
        run_log_limit=500,
        other_log_limit=500,
        keep_bytes=100,
    )
    assert (result.moved, result.rotated) == (0, 1)
    tail = (reports / "run-batch.log").read_text(encoding="utf-8")
    assert (
        tail.startswith("line 00")
        and tail.endswith("line 0099\n")
        and len(tail) <= 100
        and tail.splitlines()[0].startswith("line ")
    )
    assert (reports / "run-009.log").read_text(encoding="utf-8") == lines
    assert len(list(archive.glob("run-batch-*.log"))) == 1
