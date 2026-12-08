"""Merge conflicts: resolution by rule, hunks, the resolver card, the refusal text, the merge record (DECISIONS 092).

Port of Resolve-MergeConflicts, Get-ConflictHunks, New-MergeCard, Get-MergeCardPath, Save-MergeConflict,
Read-MergeConflict, Get-MergeKindWords, Format-MergeRefusal, Add-MergeRecord, Clear-MergeConflict, Get-MergeRawText
(core/merge_lib.ps1), Get-MergeWorktreePath and Remove-MergeWorktree (core/merge_agent_lib.ps1) and Get-PostJobChild.
Conflicts are made by real git merges in temporary repositories."""

import subprocess
from datetime import datetime
from pathlib import Path

from spec_forge.merge_conflicts import (
    Resolution,
    Resolved,
    add_merge_record,
    clear_merge_conflict,
    conflict_hunks,
    format_merge_refusal,
    merge_card,
    merge_card_path,
    merge_kind_words,
    merge_raw_text,
    merge_worktree_path,
    post_job_child,
    read_merge_conflict,
    remove_merge_worktree,
    resolve_merge_conflicts,
    save_merge_conflict,
)
from spec_forge.merge_rules import DataRels, default_path_kinds, merge_data_paths

RELS = DataRels()
UNION = default_path_kinds(RELS)["union"]
PATTERNS = merge_data_paths(Path("none.json"), RELS)
NOW = datetime(2026, 3, 5, 12, 0, 0)
QUEUE = "Docs/Tasks/QUEUE.md"
TSV = "Docs/Index/symbols.tsv"


def git(root: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=check,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def commit(root: Path, message: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


FILES = {
    QUEUE: "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n",
    TSV: "a\t1\n",
    "Docs/Reports/042.md": "Verdict: RED\n",
    "Docs/Reports/043.md": "base\n",
    "src/a.cs": "line1\nline2\nline3\n",
    "src/gone.cs": "to be deleted\n",
}


def conflicted_repo(root: Path) -> Path:
    """A repo stopped in a merge of task/042-x into auto/one: every kind of path conflicts."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    for rel, text in FILES.items():
        write(root / rel, text)
    commit(root, "base")
    git(root, "checkout", "-q", "-b", "task/042-x")
    write(root / QUEUE, "| 041 | a | done |  |  |\n| 042 | b | done | GREEN | merged |\n")
    write(root / TSV, "a\t1\nz\t26\n")
    write(root / "Docs/Reports/042.md", "Verdict: GREEN\n")
    write(root / "Docs/Reports/043.md", "task side\n")
    write(root / "src/a.cs", "line1\nTASK\nline3\n")
    (root / "src/gone.cs").unlink()
    commit(root, "job")
    git(root, "checkout", "-q", "auto/one")
    write(root / QUEUE, "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n| 044 | c | todo |  |  |\n")
    write(root / TSV, "a\t1\nb\t2\n")
    write(root / "Docs/Reports/042.md", "Verdict: NEEDS-EYES\n")
    write(root / "Docs/Reports/043.md", "batch side\n")
    write(root / "src/a.cs", "line1\nBATCH\nline3\n")
    write(root / "src/gone.cs", "batch edited it\n")
    commit(root, "batch")
    git(root, "-c", "merge.conflictStyle=diff3", "merge", "--no-ff", "--no-commit", "task/042-x", check=False)
    return root


def test_hunks_of_a_diff3_text_are_split_by_side() -> None:
    text = (
        "keep\n<<<<<<< HEAD\nmine1\nmine2\n||||||| base\nold\n=======\ntheirs\n>>>>>>> task\nmid\n"
        "<<<<<<< HEAD\nx\n=======\ny\n>>>>>>> task\n"
    )
    hunks = conflict_hunks(text.replace("\n", "\r\n"))
    assert hunks == [
        {"ours": ["mine1", "mine2"], "base": ["old"], "theirs": ["theirs"]},
        {"ours": ["x"], "base": [], "theirs": ["y"]},
    ]
    assert conflict_hunks("no conflict\n") == [] and conflict_hunks("") == []


def test_bookkeeping_conflicts_are_resolved_by_rule_and_code_is_left(tmp_path: Path) -> None:
    repo = conflicted_repo(tmp_path / "r")
    result = resolve_merge_conflicts(repo, "042", ["042"], PATTERNS, None, UNION)
    assert sorted(result.left) == ["src/a.cs", "src/gone.cs"]
    done = {item.path: (item.kind, item.how) for item in result.done}
    assert done == {
        QUEUE: ("queue", "rows"), TSV: ("union", "union"), "Docs/Reports/042.md": ("task", "task"),
        "Docs/Reports/043.md": ("data", "keep"),
    }  # fmt: skip
    queue = (repo / QUEUE).read_text(encoding="utf-8")
    assert "| 042 | b | done | GREEN | merged |" in queue and "| 044 | c | todo |" in queue
    assert (repo / TSV).read_text(encoding="utf-8") == "a\t1\nb\t2\nz\t26\n"
    assert (repo / "Docs/Reports/042.md").read_text(encoding="utf-8") == "Verdict: GREEN\n"
    assert (repo / "Docs/Reports/043.md").read_text(encoding="utf-8") == "batch side\n"
    assert git(repo, "diff", "--name-only", "--diff-filter=U").splitlines() == ["src/a.cs", "src/gone.cs"]


def test_code_files_follow_the_choices_and_a_deleted_side_is_removed(tmp_path: Path) -> None:
    repo = conflicted_repo(tmp_path / "r")
    choices = {"src/a.cs": "task", "src/gone.cs": "task"}
    result = resolve_merge_conflicts(repo, "042", ["042"], PATTERNS, choices, UNION)
    assert result.left == []
    assert "TASK" in (repo / "src/a.cs").read_text(encoding="utf-8")
    assert not (repo / "src/gone.cs").exists()  # the task side deleted it
    kept = conflicted_repo(tmp_path / "k")
    resolve_merge_conflicts(
        kept, "042", ["042"], PATTERNS, {"src/a.cs": "keep", "src/gone.cs": "keep", "x": "bad"}, UNION
    )
    assert "BATCH" in (kept / "src/a.cs").read_text(encoding="utf-8") and (kept / "src/gone.cs").exists()
    undecided = conflicted_repo(tmp_path / "u")
    assert resolve_merge_conflicts(undecided, "042", ["042"], PATTERNS, {"src/a.cs": "maybe"}, UNION).left == [
        "src/a.cs",
        "src/gone.cs",
    ]
    git(repo, "commit", "-q", "--no-edit")
    assert git(repo, "status", "--porcelain") == ""


def test_the_card_holds_the_hunks_of_code_files_and_the_rule_resolved_files(tmp_path: Path) -> None:
    repo = conflicted_repo(tmp_path / "r")
    result = resolve_merge_conflicts(repo, "042", ["042"], PATTERNS, None, UNION)
    card = merge_card(repo, "042", "task/042-x", "auto/one", ["042"], result, NOW)
    assert (card["num"], card["branch"], card["batch"], card["nums"], card["at"]) == (
        "042",
        "task/042-x",
        "auto/one",
        ["042"],
        "2026-03-05T12:00:00",
    )
    code = {f["path"]: f for f in card["files"] if f["kind"] == "code"}
    assert sorted(code) == ["src/a.cs", "src/gone.cs"]
    hunk = code["src/a.cs"]["hunks"][0]
    assert (
        hunk["ours"] == ["BATCH"] and hunk["theirs"] == ["TASK"] and hunk["base"] == ["line2"] and hunk["cut"] is False
    )
    assert code["src/gone.cs"]["hunks"] == []  # modify/delete: no markers in the file
    bookkeeping = [f for f in card["files"] if f["kind"] != "code"]
    assert sorted(f["kind"] for f in bookkeeping) == ["data", "queue", "task", "union"] and all(
        f["hunks"] == [] for f in bookkeeping
    )


def test_long_hunks_are_cut_at_forty_lines(tmp_path: Path) -> None:
    write(tmp_path / "big.cs", "<<<<<<< HEAD\n" + "\n".join(f"o{i}" for i in range(50)) + "\n=======\nt\n>>>>>>> x\n")
    card = merge_card(tmp_path, "042", "b", "a", ["042"], Resolution(["big.cs"], []), NOW)
    hunk = card["files"][0]["hunks"][0]
    assert len(hunk["ours"]) == 40 and hunk["cut"] is True and hunk["theirs"] == ["t"]


def test_the_card_is_saved_read_back_and_cleared(tmp_path: Path) -> None:
    reports = tmp_path / "Reports"
    assert merge_card_path(reports, "042") == reports / "merge-042.json"
    assert read_merge_conflict(reports, "042") is None and read_merge_conflict(reports, "x") is None
    card = {
        "num": "042",
        "branch": "task/042-x",
        "batch": "auto/one",
        "nums": ["042"],
        "at": "t",
        "files": [{"path": "ä.cs", "kind": "code", "hunks": []}],
    }
    save_merge_conflict(reports, "042", card)
    assert read_merge_conflict(reports, "042") == card and "ä.cs" in (reports / "merge-042.json").read_text(
        encoding="utf-8"
    )
    (reports / "merge-042.json").write_text("{ broken", encoding="utf-8")
    assert read_merge_conflict(reports, "042") is None
    assert clear_merge_conflict(reports, "042") == (False, 409, "no open merge conflict for 042")
    save_merge_conflict(reports, "042", card)
    cleared = clear_merge_conflict(reports, "042")
    assert (
        cleared.ok
        and cleared.code == 200
        and cleared.msg.startswith("cancelled: nothing merged")
        and not (reports / "merge-042.json").exists()
    )


def test_the_refusal_text_lists_code_files_first_in_plain_words() -> None:
    assert (
        merge_kind_words("code") == "code file, you decide"
        and merge_kind_words("queue") == "bookkeeping file, resolved automatically"
    )
    card = {
        "files": [
            {"path": "Docs/Tasks/QUEUE.md", "kind": "queue"},
            {"path": "src/a.cs", "kind": "code"},
            {"path": "src/b.cs", "kind": "code"},
        ]
    }
    assert format_merge_refusal(card) == (
        "conflicts in: src/a.cs (code file, you decide); src/b.cs (code file, you decide); "
        "Docs/Tasks/QUEUE.md (bookkeeping file, resolved automatically). "
        "Pick a version per code file on the report page."
    )


def test_the_merge_record_gets_a_header_once_and_one_line_per_decision(tmp_path: Path) -> None:
    reports = tmp_path / "Reports"
    rows = [
        Resolved("Docs/Tasks/QUEUE.md", "queue", "rows"),
        Resolved("src/a.cs", "code", "task"),
        Resolved("x", "code", "nonsense"),
    ]
    add_merge_record(reports, "042", rows, "owner", NOW)
    add_merge_record(reports, "042", [Resolved("all files", "code", "agent")], "owner", NOW)
    assert (reports / "merge-042.md").read_text(encoding="utf-8") == (
        "# Merge decisions for task 042\n\n"
        "- 2026-03-05T12:00:00 Docs/Tasks/QUEUE.md: batch file plus the task's QUEUE rows (by owner)\n"
        "- 2026-03-05T12:00:00 src/a.cs: the task's version (by owner)\n"
        "- 2026-03-05T12:00:00 x:  (by owner)\n"
        "- 2026-03-05T12:00:00 all files: job file for the agent written (by owner)\n"
    )


def test_a_whole_file_of_one_side_comes_from_the_card_only(tmp_path: Path) -> None:
    repo = conflicted_repo(tmp_path / "r")
    reports = repo / "Docs/Reports"
    result = resolve_merge_conflicts(repo, "042", ["042"], PATTERNS, None, UNION)
    save_merge_conflict(reports, "042", merge_card(repo, "042", "task/042-x", "auto/one", ["042"], result, NOW))
    assert merge_raw_text(repo, "042", "task", "src/a.cs", reports) == "line1\nTASK\nline3"
    assert merge_raw_text(repo, "042", "batch", "src/a.cs", reports) == "line1\nBATCH\nline3"
    assert merge_raw_text(repo, "042", "task", "src/SRC/A.cs", reports) is None
    assert merge_raw_text(repo, "042", "task", "README.md", reports) is None
    assert merge_raw_text(repo, "043", "task", "src/a.cs", reports) is None
    assert (
        merge_raw_text(repo, "042", "task", QUEUE, reports)
        == "| 041 | a | done |  |  |\n| 042 | b | done | GREEN | merged |"
    )


def test_the_merge_worktree_path_is_stable_per_root_and_removal_cleans_up(tmp_path: Path) -> None:
    temp = tmp_path / "tmp"
    first = merge_worktree_path(tmp_path / "A", "042", temp)
    assert first == merge_worktree_path(tmp_path / "A" / "", "042", temp) and first.name == "merge-042"
    assert (
        first != merge_worktree_path(tmp_path / "B", "042", temp)
        and first.parent.name.startswith("agent-merge-")
        and len(first.parent.name) == len("agent-merge-") + 8
    )
    assert (
        merge_worktree_path(tmp_path / "A", "042", temp).parent
        == merge_worktree_path(tmp_path / "A", "043", temp).parent
    )
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "auto/one")
    write(repo / "f.txt", "x\n")
    commit(repo, "base")
    wt = tmp_path / "wt"
    git(repo, "worktree", "add", "-q", "--detach", str(wt), "HEAD")
    remove_merge_worktree(repo, wt)
    assert not wt.exists() and "wt" not in git(repo, "worktree", "list")
    stray = tmp_path / "stray"
    write(stray / "a.txt", "x")
    remove_merge_worktree(repo, stray)
    assert not stray.exists()
    remove_merge_worktree(repo, None)


def test_a_post_job_child_is_named_from_the_command_lines(tmp_path: Path) -> None:
    root = str(tmp_path / "proj")
    other = str(tmp_path / "other")
    assert post_job_child([f"powershell -File {root}\\core\\post_job.ps1 -Job 042"], root, "") == "post-job steps"
    status = "FINISHING 042: verify tail (running)"
    assert post_job_child([f"pwsh {root}/core/post_job.ps1"], root, status) == "post-job step 'verify tail'"
    assert post_job_child([f"x {root}/scout.ps1 -Root a -Refresh"], root, "") == "scout refresh"
    assert post_job_child([f"x {root}/housekeeping run"], root.upper(), "") == "housekeeping"
    assert post_job_child([f"x {other}/post_job.ps1"], root, "") == "" and post_job_child([], root, "") == ""
    assert (
        post_job_child(["", f"x {root}/other.ps1"], root, "") == ""
        and post_job_child([f"x {root}/post_job.ps1"], "", "") == ""
    )
