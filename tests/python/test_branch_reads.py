"""Reading a task's files from its branch: report, files, diff, changes page, shot links (DECISIONS 089).

Port of Get-TaskBranch, Test-ReportStub, Invoke-GitBytes, Read-BranchFile, Get-TaskReportSource, Read-TaskReportText,
Get-TaskBranchDiff, Get-TaskDiffPageHtml and Get-BranchShotLinks of core/merge_lib.ps1. Real temporary repos."""

import subprocess
from pathlib import Path

from spec_forge.branch_reads import (
    BranchDiff,
    BranchFile,
    any_task_branch,
    branch_shot_links,
    git_bytes,
    is_report_stub,
    read_branch_file,
    read_task_report_text,
    task_branch_diff,
    task_diff_page_html,
    task_report_source,
)

REPORTS = "Docs/Reports"
GOOD = "Verdict: GREEN\n" + "body\n" * 5


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    write(root / "src/a.cs", "a\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root


def task_branch(root: Path, name: str, files: dict[str, str | bytes]) -> None:
    git(root, "checkout", "-q", "-b", name, "auto/one")
    for rel, data in files.items():
        write(root / rel, data)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", name)
    git(root, "checkout", "-q", "auto/one")


def test_a_report_is_a_stub_without_a_verdict_or_with_the_budget_placeholder() -> None:
    assert is_report_stub("") and is_report_stub("no verdict here\n") and is_report_stub("Verdict: MAYBE\n")
    assert is_report_stub("Verdict: RED\nturn budget reached\n")
    assert not is_report_stub("Verdict: GREEN\nfine\n")
    assert not is_report_stub("Verdict: RED\nturn budget reached\n" + "x" * 600)
    assert not is_report_stub("verdict: green\nturn budget reached later\n")


def test_the_task_branch_for_reading_is_the_newest_of_task_trial_rejected(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert any_task_branch(repo, "042") == ""
    task_branch(repo, "trial/042-x", {"a.txt": "1"})
    task_branch(repo, "task/042-x", {"b.txt": "2"})
    assert any_task_branch(repo, "042") == "task/042-x"
    assert any_task_branch(repo, "42") == "" and any_task_branch(tmp_path, "042") == ""


def test_git_bytes_reads_binary_output_and_reports_errors(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    ok = git_bytes(repo, ["cat-file", "blob", "HEAD:src/a.cs"])
    assert ok.ok and ok.data == b"a\n"
    bad = git_bytes(repo, ["cat-file", "blob", "HEAD:none"])
    assert not bad.ok and bad.data == b"" and bad.err


def test_a_file_of_the_reports_folder_is_read_from_the_branch_without_a_checkout(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, "task/042-x", {f"{REPORTS}/042.md": GOOD, f"{REPORTS}/scenarios/x/a.png": b"\x89PNG"})
    assert not (repo / REPORTS).exists()
    report = read_branch_file(repo, "042", "042.md", REPORTS)
    assert report.ok and report.data == GOOD.encode() and report.type == "text/plain; charset=utf-8"
    assert report.branch == "task/042-x" and report.error == ""
    shot = read_branch_file(repo, "042", "scenarios/x/a.png", REPORTS)
    assert shot.ok and shot.data == b"\x89PNG" and shot.type == "image/png"


def test_bad_names_missing_files_and_big_files_give_a_clear_error(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, "task/042-x", {f"{REPORTS}/042.md": GOOD, f"{REPORTS}/big.txt": "x" * 50})
    for rel in ("../x.md", "a b.md", ".hidden.md", "x.exe", "noext", "/abs.md"):
        assert read_branch_file(repo, "042", rel, REPORTS).error == "bad file name"
    assert read_branch_file(repo, "42", "042.md", REPORTS).error == "bad file name"
    assert (
        read_branch_file(repo, "043", "043.md", REPORTS).error
        == "branch not found: no task/043-*, trial/043-* or rejected/043-* branch"
    )
    assert read_branch_file(repo, "042", "none.md", REPORTS).error == f"not on branch task/042-x: {REPORTS}/none.md"
    big = read_branch_file(repo, "042", "big.txt", REPORTS, cap=10)
    assert not big.ok and big.error == f"file too large: {REPORTS}/big.txt is 50 bytes, the limit is 10 bytes"


def test_the_cache_is_the_callers_and_is_keyed_by_the_branch_tip(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, "task/042-x", {f"{REPORTS}/042.md": GOOD})
    cache: dict[str, BranchFile] = {}
    first = read_branch_file(repo, "042", "042.md", REPORTS, cache=cache)
    assert len(cache) == 1 and read_branch_file(repo, "042", "042.md", REPORTS, cache=cache) is first
    git(repo, "checkout", "-q", "task/042-x")
    write(repo / REPORTS / "042.md", GOOD + "more\n")
    git(repo, "commit", "-qam", "again")
    git(repo, "checkout", "-q", "auto/one")
    second = read_branch_file(repo, "042", "042.md", REPORTS, cache=cache)
    assert second is not first and second.data.endswith(b"more\n") and len(cache) == 2
    assert read_branch_file(repo, "042", "042.md", REPORTS).ok  # no cache is fine


def test_the_report_comes_from_the_tree_unless_it_is_missing_or_a_stub(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    reports = repo / REPORTS
    task_branch(repo, "task/042-x", {f"{REPORTS}/042.md": "Verdict: RED\nfrom the branch\n"})
    nothing = task_report_source(repo, "043", reports, REPORTS)
    assert nothing.text == "" and nothing.branch == "" and nothing.error.startswith("branch not found")
    from_branch = task_report_source(repo, "042", reports, REPORTS)
    assert (
        from_branch.text == "Verdict: RED\nfrom the branch\n"
        and from_branch.branch == "task/042-x"
        and from_branch.error == ""
    )
    write(reports / "042.md", "Verdict: GREEN\nfrom the tree\n")
    assert task_report_source(repo, "042", reports, REPORTS) == ("Verdict: GREEN\nfrom the tree\n", "", "")
    write(reports / "042.md", "Verdict: RED\nturn budget reached\n")
    assert task_report_source(repo, "042", reports, REPORTS).branch == "task/042-x"
    assert read_task_report_text(repo, "042", reports, REPORTS) == "Verdict: RED\nfrom the branch\n"


def test_a_stub_on_both_sides_keeps_the_tree_text(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    reports = repo / REPORTS
    task_branch(repo, "task/042-x", {f"{REPORTS}/042.md": "Verdict: RED\nturn budget reached\n"})
    write(reports / "042.md", "stub text\n")
    source = task_report_source(repo, "042", reports, REPORTS)
    assert source.text == "stub text\n" and source.branch == "" and source.error == ""


def test_the_branch_diff_is_read_against_head_and_cut_at_the_cap(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert task_branch_diff(repo, "042").error.startswith("branch not found")
    task_branch(repo, "task/042-x", {"src/b.cs": "line\n" * 40})
    diff = task_branch_diff(repo, "042")
    assert diff.branch == "task/042-x" and diff.error == "" and not diff.cut
    assert "src/b.cs" in diff.stat and "+line" in diff.diff
    cut = task_branch_diff(repo, "042", cap=30)
    assert cut.cut and len(cut.diff) == 30


def test_the_changes_page_escapes_everything() -> None:
    page = task_diff_page_html("042", BranchDiff("task/042-x", "a | 1 +", "+<b>&'\"", True, ""))
    assert (
        "<h1>Changes of task 042</h1>" in page
        and "&lt;b&gt;&amp;&#39;&quot;" in page
        and "diff cut at the size limit" in page
    )
    assert (
        "read from branch task/042-x, not merged yet: git diff HEAD...task/042-x" in page
        and "href='/report?n=042'" in page
    )
    bad = task_diff_page_html("042", BranchDiff("", "", "", False, "branch <missing>"))
    assert "<p class='bad'>branch &lt;missing&gt;</p>" in bad and "<h2>Files</h2>" not in bad


def test_shot_links_list_the_branch_shots_and_the_scenario_paths_of_the_report(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert branch_shot_links(repo, "042", "", REPORTS) == []
    shots = {f"{REPORTS}/shots/042/{n}.png": b"p" for n in ("a", "b")} | {f"{REPORTS}/shots/042/notes.txt": "t"}
    task_branch(repo, "task/042-x", shots)
    text = f"see {REPORTS}/scenarios/s1/x.png and scenarios/s2/y.JPG, scenarios/../evil.png and scenarios/s1/x.png"
    assert branch_shot_links(repo, "042", text, REPORTS) == ["shots/042/a.png", "shots/042/b.png", "scenarios/s1/x.png"]
    many = " ".join(f"scenarios/s/{i}.png" for i in range(20))
    assert len(branch_shot_links(repo, "042", many, REPORTS)) == 12
