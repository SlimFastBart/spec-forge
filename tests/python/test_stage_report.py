"""Stage times, part 3: facts read from disk, the stage report, the refused-commands report, Write-StageTimes
(DECISIONS 084).

Port of Get-StageFacts, Format-StageReport, Format-PostStepTable, Format-RefusedReport and Write-StageTimes
(core/stage_times_lib.ps1), without the run-log job statistics and the turn audit (not ported yet)."""

import os
from datetime import datetime, timedelta
from pathlib import Path

from spec_forge.stage_times import (
    DeniedShape,
    StageFacts,
    StageRow,
    VerifyTimes,
    add_intervention,
    format_post_step_table,
    format_refused_report,
    format_stage_report,
    stage_facts,
    stage_row,
    write_stage_times,
)

D = datetime(2026, 3, 5, 12, 0, 0)


def at(minutes: float) -> datetime:
    return D + timedelta(minutes=minutes)


def write(path: Path, text: str, when: datetime | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    if when:
        os.utime(path, (when.timestamp(), when.timestamp()))


def git_line(when: datetime, msg: str) -> str:
    return f"0000 1111 U <u@e> {int(when.timestamp())} +0000\t{msg}\n"


def make_project(root: Path) -> None:
    reports = root / "Docs/Reports"
    tasks = root / "Docs/Tasks"
    write(tasks / "inbox/done/042-20260305-120000-000.run", "", at(-1))
    write(tasks / "inbox/done/042-20260305-110000.run", "", at(-61))
    write(tasks / "inbox/done/notes.run", "")
    write(reports / "brief-042.md", "brief text", at(10))
    log = (
        'x\n{"a":"Verify started 2026-03-05T12:20:00\\nTIMES: BUILD 10 s, TESTS 20 s"}\n'
        '{"type":"result","duration_ms":120000,"duration_api_ms":60000}\n'
    )
    write(reports / "run-042.log", log, at(30))
    write(reports / "042.md", "| **total** | 1 | 2 | 10.0 |\nIndex miss: a\n- Index miss: b\n", at(30))
    write(
        tasks / "042-jump.md",
        "# T\n## Owner feedback (dashboard 1)\n## Continue (dashboard 1)\n## Continue (dashboard 2)\n",
        at(0),
    )
    write(tasks / "QUEUE.md", "| 042 | jump | done | auto-continued 1/2 |\n")
    write(reports / "owner_verdicts.txt", "042 REDO nope\n041 REDO other\n")
    write(
        reports / "housekeeping.log",
        "2026-03-05T12:30:40 post-job: housekeeping done in 5 s\n"
        "2026-03-05T12:31:10 post-job: scout refresh done in 20 s\n"
        "2026-03-05T12:45:00 post-job: housekeeping done in 9 s\n",
    )
    (root / ".git/logs").mkdir(parents=True)
    (root / ".git/logs/HEAD").write_text(
        git_line(at(-30), "commit: Task 042: old")
        + git_line(at(31), "commit: Task 042: add jump")
        + git_line(at(32), "merge task/042-jump: Merge made"),
        encoding="utf-8",
    )


def test_facts_are_read_from_the_files_of_a_job(tmp_path: Path) -> None:
    make_project(tmp_path)
    (found,) = stage_facts(tmp_path)
    assert (found.num, found.queued, found.start) == ("042", at(-1), at(0))
    assert (found.brief, found.end, found.brief_bytes) == (at(10), at(30), 10)
    assert found.model_min == 10.0 and found.index_miss == 2
    assert found.verify == VerifyTimes(build=10, tests=20, index=0, other=0, runs=1) and found.tool_min == 1.0
    assert (found.commit, found.merge) == (at(31), at(32))
    assert (found.post_last, found.scout_sec) == (at(31) + timedelta(seconds=10), 20)
    assert found.post_steps == {"housekeeping": 5, "scout refresh": 20}
    assert found.interventions == 2 + 1


def test_the_intervention_log_overrides_the_inference(tmp_path: Path) -> None:
    make_project(tmp_path)
    add_intervention(tmp_path / "Docs/Reports", "approve", "042", "owner", D)
    assert stage_facts(tmp_path)[0].interventions == 1


def test_only_the_newest_jobs_are_read_with_last(tmp_path: Path) -> None:
    for number in ("001", "002", "003", "004"):
        write(tmp_path / f"Docs/Tasks/inbox/done/{number}-2026030{int(number)}-120000-000.run", "", D)
    assert [f.num for f in stage_facts(tmp_path)] == ["001", "002", "003", "004"]
    assert [f.num for f in stage_facts(tmp_path, last=1)] == ["002", "003", "004"]
    assert stage_facts(tmp_path / "nowhere") == []


def test_a_job_without_files_has_empty_facts(tmp_path: Path) -> None:
    write(tmp_path / "Docs/Tasks/inbox/done/007-20260305-120000-000.run", "", at(-1))
    (found,) = stage_facts(tmp_path)
    assert (found.brief, found.end, found.model_min, found.verify, found.merge, found.post_steps) == (None,) * 6


def rows_for_report() -> list[StageRow]:
    done = StageFacts(
        num="042",
        queued=at(-1),
        start=at(0),
        brief=at(1),
        end=at(10),
        commit=at(11),
        merge=at(12),
        post_last=at(11),
        model_min=8.0,
        verify=VerifyTimes(build=20, tests=40, index=10, other=0, runs=2),
        scout_sec=20,
        post_steps={"housekeeping": 5, "scout refresh": 20},
        interventions=2,
        tool_min=1.5,
        brief_bytes=2000,
        tpt=1.5,
    )
    return [stage_row(done), stage_row(StageFacts(num="043", queued=at(11), start=at(12)))]


def test_the_stage_report_lists_jobs_top_stages_and_averages() -> None:
    text = format_stage_report(rows_for_report(), 10, datetime(2026, 3, 5, 13, 0, 0), unassigned=1)
    lines = text.splitlines()
    assert lines[0] == "# Stage times (last 10 jobs)"
    assert "Limits: queue > 2m00s, model > 12m00s, verify > 4m00s, post > 1m30s." in text
    header = next(line for line in lines if line.startswith("| Job |"))
    assert header.startswith(
        "| Job | Queue (idle) | Setup | Model | Verify (build/tests/index/other) | Post-job (scout) | Merge |"
    )
    row = next(line for line in lines if line.startswith("| 042 |"))
    assert row.startswith(
        "| 042 | 1m00s (1m00s) | 1m00s | 6m50s | 1m10s (20/40/10/0 s, 2 runs) | 1m00s (20s) | 1m00s | 12m00s |"
    )
    assert row.endswith("| 1.5 |")
    assert next(line for line in lines if line.startswith("| 043 |")).count("n/a") >= 5
    assert "## Top slow stages" in text and "| model | 6m50s | 6m50s | 0 |" in text
    assert "Verify runs per job (last 2): avg 2. Target 1.0." in text
    assert "Brief bytes per job (last 2): 042 2000." in text
    assert "Tool minutes per job (last 2): avg 1.5." in text
    assert "Owner interventions (last 2 jobs): 3 total in 1 jobs (042 x2, unassigned x1)." in text


def test_post_step_table() -> None:
    text = format_post_step_table(rows_for_report())
    assert text == (
        "## Post-job steps\n| Job | Post-job | housekeeping | slow tests | scout refresh |\n|---|---|---|---|---|\n"
        "| 042 | 1m00s | 5 s | n/a | 20 s |\n| 043 | n/a | n/a | n/a | n/a |"
    )


def test_refused_report_counts_shapes() -> None:
    facts = [
        StageFacts(
            num="1",
            denied=3,
            denied_shapes=[DeniedShape("git status", False), DeniedShape("rm -rf", True), DeniedShape("rm -rf", True)],
        ),
        StageFacts(num="2", denied=1, denied_shapes=[DeniedShape("rm -rf", False)]),
        StageFacts(num="3"),
    ]
    text = format_refused_report(facts, datetime(2026, 3, 5, 13, 0, 0))
    assert text.startswith("# Refused commands (last 2 jobs)\n")
    assert "Refused calls: 4 in 2 jobs (avg 2.0 per job)." in text
    assert "| 1 | rm -rf | 3 | 2 | 1 x2, 2 |" in text and "| 2 | git status | 1 | 0 | 1 |" in text


def test_write_stage_times_writes_both_reports(tmp_path: Path) -> None:
    make_project(tmp_path)
    text = write_stage_times(tmp_path, 10, datetime(2026, 3, 5, 13, 0, 0))
    assert (tmp_path / "Docs/Reports/stage-times.md").read_text(encoding="utf-8") == text
    assert (
        (tmp_path / "Docs/Reports/refused-commands.md")
        .read_text(encoding="utf-8")
        .startswith("# Refused commands (last 0 jobs)")
    )
    assert "| 042 |" in text
