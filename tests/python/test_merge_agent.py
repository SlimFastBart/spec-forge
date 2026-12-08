"""The merge agent library (DECISIONS 099): core/merge_agent_lib.ps1 and Request-MergeAgent of core/merge_lib.ps1.
Real temporary repositories; the agent and the verify run are stubs."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.merge_agent import (
    VerifyResult,
    approve_merge_agent,
    check_merge_report,
    clear_merge_agent,
    format_merge_agent_brief,
    format_merge_agent_prompt,
    invoke_merge_agent_claude,
    invoke_merge_agent_job,
    merge_agent_input,
    merge_agent_on,
    merge_agent_state_path,
    merge_report_sections,
    new_merge_worktree,
    read_merge_agent_state,
    request_merge_agent,
    save_merge_agent_state,
)
from spec_forge.merge_conflicts import read_merge_conflict
from spec_forge.merge_rules import DataRels
from spec_forge.task_merge import complete_task_merge

RELS = DataRels()
NOW = datetime(2026, 3, 5, 12, 0, 0)
QUEUE = "Docs/Tasks/QUEUE.md"
REPORTS = "Docs/Reports"
SECTION = (
    "## src/a.cs\n- From the batch branch: kept BATCH\n- From the task branch: kept TASK\n- Why: both\n"
    "Uncertain: none\n"
)


@pytest.fixture(autouse=True)
def identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)


def git(root: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=root, check=check, capture_output=True, text=True)
    return done.stdout.strip()


def commit_file(root: Path, rel: str, text: str, message: str = "c") -> None:
    file = root / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode())
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def conflict_repo(root: Path) -> Path:
    """auto/one and task/042-x conflict in src/a.cs (code) and QUEUE.md (bookkeeping); the card of the refused Mark
    completed is open; the checkout is on auto/one."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    commit_file(root, "src/a.cs", "line1\nline2\nline3\n", "base")
    commit_file(root, "Tests/ATests.cs", "// tests a.cs\n", "tests")
    commit_file(root, "Docs/Tasks/042-x.md", "Status: todo   Depends on:   Model: opus\nspec of 042\n", "spec 042")
    commit_file(root, "Docs/Tasks/044-q.md", "Status: done\nspec of 044\n", "spec 044")
    commit_file(root, QUEUE, "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n", "queue")
    git(root, "checkout", "-q", "-b", "task/042-x")
    commit_file(root, "src/a.cs", "line1\nTASK\nline3\n", "Task 042: change a")
    commit_file(root, QUEUE, "| 041 | a | done |  |  |\n| 042 | b | done | GREEN | merged |\n", "queue 042")
    git(root, "checkout", "-q", "auto/one")
    commit_file(root, "src/a.cs", "line1\nBATCH\nline3\n", "Task 044: change a")
    commit_file(root, "Docs/Reports/044.md", "Verdict: GREEN\n44 report\n", "report 044")
    commit_file(
        root, QUEUE, "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n| 044 | c | todo |  |  |\n", "queue 044"
    )
    refused = complete_task_merge(root, "042", RELS, root / "agent_settings.json", now=NOW)
    assert not refused.ok and read_merge_conflict(root / REPORTS, "042") is not None
    return root


def resolve_stub(wt: Path, _brief: Path, _attempt: int) -> int:
    (wt / "src/a.cs").write_text("line1\nBATCH+TASK\nline3\n")
    (wt / REPORTS).mkdir(parents=True, exist_ok=True)
    (wt / REPORTS / "merge-042.md").write_text(SECTION)
    return 0


def verify_ok(_wt: Path) -> VerifyResult:
    return VerifyResult(True, "PASS 12 tests")


def run_job(repo: Path, tmp_path: Path, agent=resolve_stub, verify=verify_ok, attempts: int = 2):  # type: ignore[no-untyped-def]
    return invoke_merge_agent_job(
        repo, "042", RELS, repo / "agent_settings.json", agent, verify, NOW, attempts, temp_dir=tmp_path / "tmp"
    )


# --- settings and state


def test_the_agent_is_on_by_default_and_the_setting_turns_it_off(tmp_path: Path) -> None:
    settings = tmp_path / "s.json"
    assert merge_agent_on(settings)
    settings.write_text(json.dumps({"merge_agent": False}))
    assert not merge_agent_on(settings)


def test_the_state_round_trips_and_a_bad_one_reads_as_none(tmp_path: Path) -> None:
    reports = tmp_path / "Reports"
    reports.mkdir()
    assert read_merge_agent_state(reports, "042") is None
    save_merge_agent_state(reports, "042", {"num": "042", "state": "ready", "note": "ąę"})
    assert merge_agent_state_path(reports, "042").name == "merge-042-agent.json"
    assert read_merge_agent_state(reports, "042") == {"num": "042", "state": "ready", "note": "ąę"}
    merge_agent_state_path(reports, "042").write_text("{broken")
    assert read_merge_agent_state(reports, "042") is None
    assert read_merge_agent_state(reports, "42") is None


# --- pure texts


def test_the_prompt_names_the_brief_and_the_task() -> None:
    assert format_merge_agent_prompt("/x/brief.md", "042") == (
        "You are the merge agent for task 042. Read the brief /x/brief.md and follow it exactly. "
        "Work only in the current folder."
    )


def test_report_sections_are_parsed_and_checked() -> None:
    text = SECTION + "\n## `src/b.cs`\n- From the batch branch: x\n- Why: y\n"
    sections = merge_report_sections(text)
    assert sections[0] == {
        "path": "src/a.cs",
        "batch": "kept BATCH",
        "task": "kept TASK",
        "why": "both",
        "uncertain": "none",
    }
    assert sections[1]["path"] == "src/b.cs" and sections[1]["task"] == ""
    check = check_merge_report(text, ["src/a.cs", "src/b.cs", "src/c.cs"])
    assert check.stop == "" and check.missing == ["src/b.cs", "src/c.cs"]
    assert check_merge_report("STOP: cannot keep both\n", ["src/a.cs"]).stop == "cannot keep both"


def test_the_brief_holds_the_contract_the_hunks_and_the_task_texts() -> None:
    hunk = {"ours": ["BATCH"], "theirs": ["TASK"], "base": ["line2"]}
    data = {
        "num": "042",
        "branch": "task/042-x",
        "base": "abc",
        "files": [{"path": "src/a.cs", "hunks": [hunk], "code": "line1\n<<<<<<<", "tests": ["Tests/ATests.cs"]}],
        "tasks": [{"num": "042", "side": "task branch", "spec": "S" * 4100, "report": ""}],
    }
    brief = format_merge_agent_brief(data, "042", 2, 3, "verify failed: boom")
    assert brief.startswith(
        "# Merge agent brief: task 042 (attempt 2 of 3)\n\nThe current folder is a temp git worktree."
    )
    assert "- Never drop either side's change silently: Docs/Reports/merge-042.md says what you kept" in brief
    assert "## The last attempt failed\nverify failed: boom" in brief
    assert "### src/a.cs\nCovering tests: Tests/ATests.cs" in brief
    assert (
        "Hunk 1, batch branch:\n```\nBATCH\n```\nHunk 1, task branch:\n```\nTASK\n```\n"
        "Hunk 1, common ancestor:\n```\nline2\n```" in brief
    )
    assert "### Task 042 (task branch)" in brief and brief.count("S") >= 4000 and "\n(cut)\n```" in brief
    assert "last attempt failed" not in format_merge_agent_brief(data, "042")


# --- the temp worktree and the agent's input


def test_the_merge_worktree_is_made_at_the_batch_tip_with_bookkeeping_resolved(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    result = new_merge_worktree(repo, "042", "task/042-x", "auto/one", ["042"], RELS, repo / "s.json", tmp_path / "tmp")
    assert result.ok and result.wt is not None and result.wt.is_dir()
    assert result.base == git(repo, "rev-parse", "auto/one")
    assert result.left == ["src/a.cs"] and [d.path for d in result.done] == [QUEUE]
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/one"


def test_no_batch_or_no_task_branch_gives_no_worktree(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    for batch, branch in (("nope", "task/042-x"), ("auto/one", "")):
        result = new_merge_worktree(repo, "042", branch, batch, ["042"], RELS, repo / "s.json", tmp_path / "tmp")
        assert (result.ok, result.msg) == (False, f"no batch branch '{batch}' or no task branch for 042")


def test_the_agent_input_has_hunks_code_tests_and_both_sides_tasks(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    wt = new_merge_worktree(repo, "042", "task/042-x", "auto/one", ["042"], RELS, repo / "s.json", tmp_path / "tmp")
    assert wt.wt is not None
    data = merge_agent_input(repo, wt.wt, "042", "task/042-x", wt.base, wt.left, RELS)
    assert data["num"] == "042" and data["branch"] == "task/042-x" and data["base"] == wt.base
    (entry,) = data["files"]
    assert entry["path"] == "src/a.cs" and entry["tests"] == ["Tests/ATests.cs"]
    assert entry["hunks"] == [{"ours": ["BATCH"], "base": ["line2"], "theirs": ["TASK"]}]
    assert entry["code"].startswith("line1\n<<<<<<<")
    assert [(t["num"], t["side"]) for t in data["tasks"]] == [("042", "task branch"), ("044", "batch branch")]
    assert data["tasks"][1]["spec"].startswith("Status: done") and data["tasks"][1]["report"].startswith(
        "Verdict: GREEN"
    )


# --- the request


def test_requesting_the_agent_writes_the_job_files_and_a_queued_state(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    out = request_merge_agent(repo, "042", RELS, repo / "agent_settings.json", NOW)
    assert (out.ok, out.code) == (True, 200)
    assert out.msg == (
        "job merge-042 queued: the merge agent resolves src/a.cs in a temp worktree and runs verify; "
        "nothing merged until you accept"
    )
    job = (repo / "Docs/Tasks/inbox/042-resolve.md").read_text()
    assert job.startswith("# Resolve the merge of task 042\n\nPriority: high   Branch: task/042-x   Into: auto/one\n")
    assert "## src/a.cs (code file, you decide)\nHunk 1, Current (batch branch):\n```\nBATCH\n```" in job
    assert (repo / "Docs/Tasks/inbox/merge-042.run").read_text() == "src/a.cs\n"
    state = read_merge_agent_state(repo / REPORTS, "042")
    assert state is not None and state["state"] == "queued" and state["batch"] == "auto/one"
    assert "all files: job file for the agent written (by owner)" in (repo / REPORTS / "merge-042.md").read_text()
    assert request_merge_agent(repo, "042", RELS, repo / "agent_settings.json", NOW).msg == (
        "the merge agent already has 042 (queued)"
    )


def test_requesting_is_refused_without_a_card_with_the_agent_off_or_for_bookkeeping_only(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    assert request_merge_agent(repo, "043", RELS, repo / "s.json", NOW).msg == "no open merge conflict for 043"
    (repo / "agent_settings.json").write_text(json.dumps({"merge_agent": False}))
    off = request_merge_agent(repo, "042", RELS, repo / "agent_settings.json", NOW)
    assert off.msg == "the merge agent is off (agent_settings.json merge_agent); pick a version per file"
    card = read_merge_conflict(repo / REPORTS, "042")
    assert card is not None
    card["files"] = [f for f in card["files"] if f["kind"] != "code"]
    (repo / REPORTS / "merge-042.json").write_text(json.dumps(card))
    (repo / "agent_settings.json").unlink()
    only = request_merge_agent(repo, "042", RELS, repo / "agent_settings.json", NOW)
    assert only.msg == "only bookkeeping conflicts, no agent job: press Mark completed"


# --- the job


def test_a_verified_resolution_becomes_a_ready_branch_and_nothing_else_moves(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    head = git(repo, "rev-parse", "HEAD")
    state = run_job(repo, tmp_path)
    assert state["state"] == "ready" and state["attempts"] == 1 and state["verify"] == "PASS 12 tests"
    assert state["mergeBranch"] == "merge/042-x" and state["batch"] == "auto/one" and state["base"] == head
    assert state["note"] == "verify passed; nothing is merged until you press Accept and complete"
    assert [f["path"] for f in state["files"]] == ["src/a.cs"]
    assert git(repo, "show", "merge/042-x:src/a.cs") == "line1\nBATCH+TASK\nline3"
    assert "Verify: PASS 12 tests" in git(repo, "show", "merge/042-x:Docs/Reports/merge-042.md")
    assert git(repo, "log", "-1", "--format=%s", "merge/042-x") == "Merge task 042 (merge agent, verify passed)"
    assert git(repo, "rev-parse", "HEAD") == head and (repo / "src/a.cs").read_text() == "line1\nBATCH\nline3\n"
    assert "BATCH" in state["diffBatch"] and "TASK" in state["diffTask"]
    assert git(repo, "worktree", "list").count("\n") == 0
    assert read_merge_conflict(repo / REPORTS, "042") is not None
    saved = read_merge_agent_state(repo / REPORTS, "042")
    assert saved is not None and saved["state"] == "ready"
    assert (
        (repo / REPORTS / "brief-merge-042.md").read_text().startswith("# Merge agent brief: task 042 (attempt 1 of 2)")
    )


def test_markers_left_twice_leave_the_card_and_a_note(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    state = run_job(repo, tmp_path, agent=lambda wt, brief, i: 0)
    assert state["state"] == "needs you" and state["attempts"] == 2
    assert state["note"] == "not ready after 2 attempt(s): conflict markers left in src/a.cs"
    assert "branch" in state and git(repo, "branch", "--list", "merge/*") == ""
    record = (repo / REPORTS / "merge-042.md").read_text()
    assert (
        record.startswith("# Merge decisions for task 042\n")
        and "## Merge agent: needs you (2026-03-05T12:00:00)" in record
    )
    assert git(repo, "worktree", "list").count("\n") == 0 and read_merge_conflict(repo / REPORTS, "042") is not None


def test_a_stop_ends_the_job_at_once(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")

    def stop(wt: Path, _b: Path, _i: int) -> int:
        (wt / REPORTS).mkdir(parents=True, exist_ok=True)
        (wt / REPORTS / "merge-042.md").write_text("STOP: cannot keep both\n")
        return 0

    state = run_job(repo, tmp_path, agent=stop)
    assert (state["state"], state["attempts"], state["note"]) == ("needs you", 1, "the agent stopped: cannot keep both")
    assert "cannot keep both" in (repo / REPORTS / "merge-042.md").read_text()


def test_a_missing_section_and_a_failing_verify_make_the_attempt_fail(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")

    def no_sections(wt: Path, _b: Path, _i: int) -> int:
        (wt / "src/a.cs").write_text("line1\nBOTH\nline3\n")
        return 0

    state = run_job(repo, tmp_path, agent=no_sections, attempts=1)
    assert state["note"] == (
        "not ready after 1 attempt(s): Docs/Reports/merge-042.md has no complete section "
        "(batch, task, why) for src/a.cs"
    )
    again = conflict_repo(tmp_path / "r2")
    state = run_job(again, tmp_path, verify=lambda wt: VerifyResult(False, "boom"))
    assert state["note"] == "not ready after 2 attempt(s): verify failed: boom" and state["verify"] == "boom"


def test_a_second_attempt_gets_the_last_failure_in_its_brief(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    seen: list[str] = []

    def agent(wt: Path, brief: Path, attempt: int) -> int:
        seen.append(brief.read_text())
        return resolve_stub(wt, brief, attempt) if attempt == 2 else 0

    state = run_job(repo, tmp_path, agent=agent)
    assert state["state"] == "ready" and state["attempts"] == 2
    assert (
        "last attempt failed" not in seen[0]
        and "## The last attempt failed\nconflict markers left in src/a.cs" in seen[1]
    )


def test_the_job_needs_a_card_and_a_code_conflict(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    (repo / REPORTS / "merge-042.json").unlink()
    state = run_job(repo, tmp_path)
    assert state["state"] == "needs you" and state["note"] == "no open merge conflict for 042"


# --- Accept and Discard


def ready_repo(tmp_path: Path) -> Path:
    repo = conflict_repo(tmp_path / "r")
    assert run_job(repo, tmp_path)["state"] == "ready"
    return repo


def approve(repo: Path, running: str = "", procs: list[str] | None = None, status: str = ""):  # type: ignore[no-untyped-def]
    return approve_merge_agent(
        repo, "042", RELS, repo / "agent_settings.json", running=running, now=NOW, procs=procs or [], status=status
    )


def test_accepting_fast_forwards_cleans_up_and_marks_completed(tmp_path: Path) -> None:
    repo = ready_repo(tmp_path)
    out = approve(repo)
    assert out.ok and out.code == 200 and out.msg.startswith("042 merged with the agent's resolution (")
    assert out.msg.endswith("). 042 COMPLETED 2026-03-05T12:00:00")
    assert (repo / "src/a.cs").read_text() == "line1\nBATCH+TASK\nline3\n"
    assert git(repo, "branch", "--list", "merge/*") == ""
    for name in ("merge-042-agent.json", "merge-042.json", "refusal-042.txt"):
        assert not (repo / REPORTS / name).exists()
    assert (
        "all code files: the merge agent's resolution, verify passed, accepted (by owner)"
        in (repo / REPORTS / "merge-042.md").read_text()
    )
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == f"M {REPORTS}/merge-042.md"  # the record line


def test_accepting_refuses_without_a_ready_state_a_running_job_or_a_finishing_step(tmp_path: Path) -> None:
    plain = conflict_repo(tmp_path / "p")
    assert approve(plain).msg == "no ready agent resolution for 042"
    repo = ready_repo(tmp_path)
    assert approve(repo, running="043").msg == "a job is running (043), try again after it"
    finishing = approve(repo, procs=[f"pwsh post_job.ps1 {repo}"], status="FINISHING 042: verify (1 min)")
    assert (
        finishing.msg
        == "the last job's post-job step 'verify' is still running (FINISHING); try again after it, nothing merged"
    )


def test_accepting_refuses_when_the_checkout_or_the_batch_moved(tmp_path: Path) -> None:
    repo = ready_repo(tmp_path)
    git(repo, "checkout", "-q", "-b", "other")
    assert approve(repo).msg == "the checkout is on 'other', not on auto/one; nothing merged"
    git(repo, "checkout", "-q", "auto/one")
    commit_file(repo, "src/other.cs", "x\n", "batch moved")
    stale = approve(repo)
    assert not stale.ok and stale.msg.startswith("stale: auto/one moved since the agent started (base ")
    assert stale.msg.endswith("press Discard and ask the agent again. Nothing merged.")


def test_accepting_refuses_when_the_branch_is_gone_or_own_changes_would_be_lost(tmp_path: Path) -> None:
    repo = ready_repo(tmp_path)
    (repo / "src/a.cs").write_text("line1\nMY EDIT\nline3\n")
    blocked = approve(repo)
    assert blocked.msg == (
        "your own uncommitted changes in src/a.cs would be overwritten; commit, stash or discard them first. "
        "Nothing merged."
    )
    assert (repo / "src/a.cs").read_text() == "line1\nMY EDIT\nline3\n"
    git(repo, "checkout", "-q", "--", "src/a.cs")
    git(repo, "branch", "-q", "-D", "merge/042-x")
    assert approve(repo).msg == "the branch merge/042-x is gone; press Discard and ask the agent again"


def test_discarding_removes_the_branch_and_the_state_but_keeps_the_card(tmp_path: Path) -> None:
    repo = ready_repo(tmp_path)
    out = clear_merge_agent(repo, "042", RELS, tmp_path / "tmp")
    assert (out.ok, out.code) == (True, 200) and out.msg.startswith(
        "discarded: the agent's worktree and branch are gone"
    )
    assert git(repo, "branch", "--list", "merge/*") == "" and read_merge_agent_state(repo / REPORTS, "042") is None
    assert read_merge_conflict(repo / REPORTS, "042") is not None
    assert clear_merge_agent(repo, "042", RELS, tmp_path / "tmp").msg == "no agent resolution for 042"


def test_discarding_waits_for_a_running_agent(tmp_path: Path) -> None:
    repo = conflict_repo(tmp_path / "r")
    save_merge_agent_state(repo / REPORTS, "042", {"num": "042", "state": "running", "mergeBranch": "merge/042-x"})
    out = clear_merge_agent(repo, "042", RELS, tmp_path / "tmp")
    assert (out.ok, out.code, out.msg) == (False, 409, "the merge agent is still running for 042; try again after it")


# --- the claude call


@pytest.mark.skipif(sys.platform == "win32", reason="the stub claude is a #! script")
def test_the_claude_call_runs_in_the_worktree_and_logs_the_stream(tmp_path: Path) -> None:
    stub = tmp_path / "claude"
    stub.write_text(
        f"#!{sys.executable}\nimport os, sys\nprint(os.getcwd())\nprint(' '.join(sys.argv[1:]))\nsys.exit(3)\n"
    )
    stub.chmod(0o755)
    wt = tmp_path / "wt"
    wt.mkdir()
    log = tmp_path / "run.log"
    code = invoke_merge_agent_claude(str(stub), wt, "do it", log, "opus", 60)
    assert code == 3
    lines = log.read_text().splitlines()
    assert lines[0] == str(wt.resolve())
    assert (
        lines[1]
        == "-p do it --model opus --permission-mode acceptEdits --output-format stream-json --verbose --max-turns 60"
    )
