"""The command line: each command on small files, and a check that nothing is written."""

import hashlib
from pathlib import Path

import pytest

from spec_forge.cli import main

# Line numbers: 1 title, 2 blank, 3 header, 4 separator, 5 row 001, 6 row 002, 7 row 003, 8 row 004.
QUEUE = """# Task queue

| # | File | Status | Verdict | Report |
|---|---|---|---|---|
| 001 | 001-foo.md | done | GREEN | Reports/001.md |
| 002 | 002-bar.md | done | GREEN | Reports/002.md; ok |
| 003 | 003-gone.md | todo |  |  |
| 004 | 004-x.md | GREEN | Reports/004.md | ok |
"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def tasks(tmp_path: Path) -> Path:
    folder = tmp_path / "tasks"
    folder.mkdir()
    for name in ("001-foo.md", "002-bar.md", "004-x.md"):
        (folder / name).write_text("spec", encoding="utf-8")
    return folder


def test_queue_counts_valid_rows_and_names_the_problem_lines(
    tmp_path: Path, tasks: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    queue = tmp_path / "QUEUE.md"
    queue.write_text(QUEUE, encoding="utf-8")
    before = digest(queue)
    code = main(["queue", str(queue), "--tasks", str(tasks)])
    out = capsys.readouterr().out
    assert "rows valid: 2, problems: 2" in out
    assert "line 7: invalid" in out  # row 003: no spec file, status todo with no verdict
    assert "line 8: repairable" in out  # row 004: the verdict landed in the status cell
    assert code == 1
    assert digest(queue) == before  # read-only: the queue file is not written


def test_queue_with_only_valid_rows_exits_zero(tmp_path: Path, tasks: Path, capsys: pytest.CaptureFixture[str]) -> None:
    queue = tmp_path / "QUEUE.md"
    queue.write_text("| 001 | 001-foo.md | done | GREEN | Reports/001.md |\n", encoding="utf-8")
    assert main(["queue", str(queue), "--tasks", str(tasks)]) == 0
    assert "problems: 0" in capsys.readouterr().out


def test_verdict_green_report_exits_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = tmp_path / "001.md"
    report.write_text("# Report 001\nVerdict: GREEN\n", encoding="utf-8")
    assert main(["verdict", str(report)]) == 0
    assert "verdict: GREEN, job red: no" in capsys.readouterr().out


def test_verdict_red_report_exits_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = tmp_path / "002.md"
    report.write_text("Verdict: RED\n", encoding="utf-8")
    assert main(["verdict", str(report)]) == 1
    assert "job red: yes" in capsys.readouterr().out


def test_limit_with_no_sample_lets_the_job_start(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["limit", "--now", "2026-12-03T12:00:00"]) == 0
    assert '"block": false' in capsys.readouterr().out


def test_limit_blocks_on_a_full_window(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sample = tmp_path / "sample.json"
    sample.write_text('{"five": 95, "five_resets": null, "seven": 10, "seven_resets": null}', encoding="utf-8")
    assert main(["limit", str(sample), "--now", "2026-12-03T12:00:00"]) == 1
    assert '"block": true' in capsys.readouterr().out


def test_builder_prints_the_setting_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["builder", "sonnet"]) == 0
    assert capsys.readouterr().out.startswith("sonnet")
