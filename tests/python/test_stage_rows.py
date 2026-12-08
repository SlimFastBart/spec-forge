"""Stage times, part 2: rows, slowest stage, limits, top stages, averages, tool minutes, read back (DECISIONS 083).

Port of Get-StageRow, Get-StageRows, Get-StageTop, Get-VerifyRunsAvg, Get-RowAvg, Get-ToolMinutes,
ConvertFrom-StageSpan and Read-StageRows (core/stage_times_lib.ps1) and of Get-MdTable (core/progress_lib.ps1)."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from spec_forge.md_table import md_cells, md_table
from spec_forge.stage_times import (
    STAGE_LIMITS,
    StageFacts,
    ToolMinutes,
    VerifyTimes,
    read_stage_rows,
    row_avg,
    stage_row,
    stage_rows,
    stage_span,
    stage_top,
    tool_minutes,
    verify_runs_avg,
)

T0 = datetime(2026, 3, 5, 12, 0, 0)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def facts(**changes: Any) -> StageFacts:
    base = StageFacts(num="042", queued=at(0), start=at(30), brief=at(60), end=at(600), commit=at(610), merge=at(640))
    return replace(base, **changes)


def test_a_row_has_the_stage_seconds() -> None:
    row = stage_row(
        facts(model_min=8.0, verify=VerifyTimes(build=20, tests=40, index=10, other=0, runs=2), post_last=at(700))
    )
    assert (row.wait, row.queue, row.setup, row.verify, row.model) == (30, 30, 30, 70, 410)
    assert (row.post, row.merge, row.total) == (100, 30, 700)
    assert row.slowest == "model" and row.over == ["post"] and row.gap_seconds is None


def test_total_ends_at_the_merge_without_post_job() -> None:
    row = stage_row(facts())
    assert (row.total, row.post, row.model, row.verify) == (640, None, None, None)
    assert stage_row(facts(merge=None)).total == 600


def test_model_is_na_without_minutes_or_when_verify_is_longer() -> None:
    assert stage_row(facts(model_min=0.0)).model is None
    long_verify = VerifyTimes(build=100, tests=0, index=0, other=0, runs=1)
    assert stage_row(facts(model_min=1.0, verify=long_verify)).model is None


def test_queue_counts_only_the_idle_part_and_negatives_become_zero() -> None:
    row = stage_row(facts(queued=at(0), start=at(300)), prev_end=at(250))
    assert (row.wait, row.queue) == (300, 50)
    early = stage_row(facts(queued=at(31), start=at(30)))
    assert (early.wait, early.queue) == (0, 0)


def test_limits_mark_the_stages_over() -> None:
    assert STAGE_LIMITS == {"queue": 120, "model": 720, "verify": 240, "post": 90}
    row = stage_row(facts(queued=at(0), start=at(500), model_min=20.0, post_last=at(800)))
    assert row.over == ["queue", "model", "post"] and row.slowest == "model"


def test_rows_chain_the_previous_end_and_the_gap() -> None:
    first = facts(num="001", queued=at(0), start=at(10), end=at(100), merge=None, commit=None)
    second = facts(num="002", queued=at(5), start=at(200), end=at(400), merge=None, commit=None)
    rows = stage_rows([second, first])
    assert [r.num for r in rows] == ["001", "002"]
    assert rows[0].gap_seconds == 100 and rows[1].gap_seconds is None
    assert rows[1].queue == 100 and rows[1].wait == 195


def test_top_stages_and_averages() -> None:
    rows = [
        stage_row(facts(num="1", model_min=10.0, tpt=1.0, turns=10)),
        stage_row(facts(num="2", model_min=20.0, tpt=2.0, verify=VerifyTimes(runs=3), turns=None)),
    ]
    top = stage_top(rows, 2)
    assert top[0].stage == "model" and len(top) == 2
    model = next(t for t in stage_top(rows, 6) if t.stage == "model")
    assert model.total == 600 + 1200 - 0 and model.avg == 900 and model.over == 1
    assert verify_runs_avg(rows) == 3.0 and verify_runs_avg([stage_row(facts())]) is None
    assert row_avg(rows, "tpt") == 1.5 and row_avg(rows, "turns") == 10.0 and row_avg(rows, "greps") is None


def test_tool_minutes_from_result_lines() -> None:
    text = (
        '{"type":"result","duration_ms":120000,"duration_api_ms":90000}\n'
        '{"duration_api_ms":30000,"duration_ms":60000}\n'
        '{"type":"assistant","duration_ms":5}\n'
    )
    assert tool_minutes(text) == ToolMinutes(wall=3.0, api=2.0, tool=1.0)
    assert tool_minutes("nothing") is None


def test_stage_span_reads_a_cell() -> None:
    assert [stage_span(v) for v in ("8m44s", "54s", "1h02m03s", "2m11s (2/119/8/2 s, 2 runs)", "n/a", "", "5m")] == [
        524,
        54,
        3723,
        131,
        None,
        None,
        300,
    ]


def test_markdown_tables() -> None:
    assert md_cells(" | a | b c | ") == ["a", "b c"]
    table = md_table(["text", "| h1 | h2 |", "|---|:--:|", "| 1 | 2 |", "", "| 3 | 4 |"])
    assert table.head == ["h1", "h2"] and table.rows == [["1", "2"], ["3", "4"]]
    assert md_table(["no table"]).head is None


def test_the_written_stage_table_is_read_back(tmp_path: Path) -> None:
    assert read_stage_rows(tmp_path) == []
    (tmp_path / "stage-times.md").write_text(
        "# Stage times\n\nintro\n\n"
        "| Job | Queue (idle) | Setup | Model | Verify (b/t) | Post-job (scout) | Merge |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 042 | 1m00s (30s) | 54s | 8m44s | 2m11s (2/119/8/2 s, 2 runs) | 1m30s (20s) | n/a |\n"
        "| 043 | 10s (10s) | n/a | 5m00s | n/a | n/a | n/a |\n\n"
        "| Stage | Total |\n|---|---|\n| model | 13m |\n",
        encoding="utf-8",
    )
    rows = read_stage_rows(tmp_path)
    assert [(r.num, r.scout, r.build, r.verify, r.review) for r in rows] == [
        ("042", 54, 524, 131, 90),
        ("043", None, 300, None, None),
    ]
