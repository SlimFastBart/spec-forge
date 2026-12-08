"""Stage times, part 1: interventions, durations, verify times, done job names, setup end (DECISIONS 082).

Port of the first part of core/stage_times_lib.ps1 (Add-Intervention, Read-Interventions, Get-InterventionCounts,
Get-Secs, Format-Dur, Get-VerifyTimes, Get-DoneRunName, ConvertFrom-DoneRunName, Get-MissingVerifyLine,
Add-MissingVerifyTimes, Get-SetupEnd, Get-UsageMinutes)."""

import json
from datetime import datetime, timedelta
from pathlib import Path

from spec_forge.stage_times import (
    Intervention,
    VerifyTimes,
    add_intervention,
    add_missing_verify_times,
    done_run_name,
    format_dur,
    get_secs,
    intervention_counts,
    missing_verify_line,
    parse_done_run_name,
    read_interventions,
    setup_end,
    usage_minutes,
    verify_times,
)

T0 = datetime(2026, 3, 5, 14, 30, 0)


def test_interventions_are_appended_read_and_counted(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    assert add_intervention(reports, "approve", "042", "owner", T0) is True
    assert add_intervention(reports, "dashboard-restart", "", "watchdog\tx", T0) is True
    assert add_intervention(reports, "made-up", "042", "owner", T0) is False
    text = (reports / "interventions.log").read_text(encoding="utf-8")
    assert text == "2026-03-05T14:30:00\tapprove\t042\towner\n2026-03-05T14:30:00\tdashboard-restart\t-\twatchdog x\n"
    with (reports / "interventions.log").open("ab") as handle:
        handle.write(b"junk\n2026-03-05T14:30:00\tredo\tbad job\towner\n2026-03-05T14:30:00\tredo\tR12\towner\n")
    lines = read_interventions(reports)
    assert [(i.kind, i.job, i.who) for i in lines] == [
        ("approve", "042", "owner"),
        ("dashboard-restart", "-", "watchdog x"),
        ("redo", "R12", "owner"),
    ]
    counts = intervention_counts(lines + [Intervention("2026-03-05T14:30:00", "ok", "042", "owner")])
    assert counts.per_job == {"042": 2, "R12": 1} and counts.unassigned == 1
    assert read_interventions(tmp_path / "none") == []


def test_seconds_and_durations() -> None:
    assert get_secs(None, T0) is None and get_secs(T0, None) is None
    assert get_secs(T0, T0 + timedelta(seconds=90.4)) == 90
    assert [format_dur(v) for v in (None, 5, 59.6, 60, 125, 3725, -75)] == [
        "n/a",
        "5s",
        "1m00s",
        "1m00s",
        "2m05s",
        "62m05s",
        "-1m15s",
    ]


LOG = (
    'x\n{"a":"Verify started 2026-03-05T14:00:00\\nTIMES: BUILD 12 s, TESTS 30 s, INDEX 3 s"}\n'
    "Verify started 2026-03-05T14:10:00\nTIMES: BUILD 10 s, SCENARIO 5 s\n"
    "Verify started 2026-03-05T14:10:00\nTIMES: BUILD 99 s\n"
    "Verify started 2026-03-05T13:00:00\nTIMES: BUILD 7 s\n"
    "Verify started 2026-03-05T14:20:00\nno times here\n"
)


def test_verify_times_sum_runs_since_a_moment() -> None:
    assert verify_times(LOG, None) == VerifyTimes(build=29, tests=30, index=3, other=5, runs=3)
    since = datetime(2026, 3, 5, 14, 5, 0)
    assert verify_times(LOG, since) == VerifyTimes(build=10, tests=0, index=0, other=5, runs=1)
    assert verify_times("", None) is None and verify_times("nothing", None) is None
    quoted = 'a "Verify started 2026-03-05T14:00:00 TIMES: BUILD 1 s'
    assert verify_times(quoted, None) is not None
    assert verify_times("see Verify started 2026-03-05T14:00:00 TIMES: BUILD 1 s", None) is None


def test_done_job_names() -> None:
    at = datetime(2026, 3, 5, 14, 30, 7, 123456)
    assert done_run_name("042", at) == "042-20260305-143007-123.run"
    parsed = parse_done_run_name("042-20260305-143007-123.run")
    assert parsed == ("042", datetime(2026, 3, 5, 14, 30, 7, 123000))
    assert parse_done_run_name("042-20260305-143007.run") == ("042", datetime(2026, 3, 5, 14, 30, 7))
    assert parse_done_run_name("batch.run") is None and parse_done_run_name("42-20260305-143007.run") is None


VERIFY = "Verify started 2026-03-05T14:00:00\nTIMES: BUILD 2 s, TESTS 5 s\nVERIFY: PASS\n"


def test_a_verify_missing_from_the_run_log_is_found() -> None:
    line = missing_verify_line("log without it", VERIFY, None)
    assert json.loads(line) == {
        "type": "watcher",
        "subtype": "verify_times",
        "text": "Verify started 2026-03-05T14:00:00\nTIMES: BUILD 2 s, TESTS 5 s\nVERIFY: PASS",
    }
    assert missing_verify_line("Verify started 2026-03-05T14:00:00\nTIMES: BUILD 2 s", VERIFY, None) == ""
    assert missing_verify_line("", VERIFY, datetime(2026, 3, 5, 15, 0, 0)) == ""
    assert missing_verify_line("", "Verify started 2026-03-05T14:00:00\n", None) == ""
    assert missing_verify_line("", "TIMES: BUILD 2 s", None) == ""


def test_the_missing_line_is_appended_once(tmp_path: Path) -> None:
    reports = tmp_path
    assert add_missing_verify_times(reports, "042", None) is False
    (reports / "run-042.log").write_text("start\n", encoding="utf-8")
    (reports / "last_verify.txt").write_text(VERIFY, encoding="utf-8")
    assert add_missing_verify_times(reports, "042", None) is True
    assert add_missing_verify_times(reports, "042", None) is False
    assert (reports / "run-042.log").read_text(encoding="utf-8").count("verify_times") == 1


def test_setup_end_rules() -> None:
    start = T0
    brief = T0 + timedelta(minutes=15)
    created = T0 + timedelta(seconds=40)
    assert setup_end(brief, created, start) == created
    assert setup_end(brief, None, start) == brief
    assert setup_end(None, created, start) == created
    early = T0 - timedelta(minutes=5)
    end = brief + timedelta(seconds=60)
    assert setup_end(brief, early, start, end) is None
    assert setup_end(brief, early, start, brief + timedelta(minutes=10)) == brief
    assert setup_end(None, None, start) is None


def test_usage_minutes() -> None:
    report = "| **total** | 12 | 3 | 4.5 |\nother\n"
    assert usage_minutes(report) == 4.5
    assert usage_minutes("| **total** | 12 | 3 | 0.0 |") == 0.0
    assert usage_minutes("no usage block") is None
