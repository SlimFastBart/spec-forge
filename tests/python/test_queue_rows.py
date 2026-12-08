"""Port of tests/queue_rows.Tests.ps1 (DECISIONS 009): the same 11 cases."""

from pathlib import Path

import pytest

from spec_forge.queue_rows import (
    format_queue_row,
    get_queue_cells,
    is_queue_row_valid,
    repair_queue_row,
)


def test_get_queue_cells_splits_a_valid_row_into_five_cells() -> None:
    assert get_queue_cells("| 001 | 001-foo.md | done | GREEN | note |") == [
        "001",
        "001-foo.md",
        "done",
        "GREEN",
        "note",
    ]


def test_get_queue_cells_returns_none_for_a_line_that_is_not_a_row() -> None:
    assert get_queue_cells("# Queue") is None


def test_format_builds_the_row_text_from_fields() -> None:
    assert format_queue_row("002", "002-x.md", "done", "GREEN", "ok") == "| 002 | 002-x.md | done | GREEN | ok |"


def test_format_turns_a_pipe_in_the_note_into_a_slash() -> None:
    line = format_queue_row("003", "003-y.md", "todo", "", "a|b")
    assert line == "| 003 | 003-y.md | todo | | a/b |"
    assert len(get_queue_cells(line) or []) == 5


def test_format_writes_an_empty_cell_as_one_space() -> None:
    assert format_queue_row("004", "004-z.md", "todo", "", "") == "| 004 | 004-z.md | todo | | |"


def test_repair_moves_a_verdict_out_of_the_status_cell() -> None:
    line = "| 002 | 002-x.md | GREEN | Reports/002.md | ok |"
    assert repair_queue_row(line) == "| 002 | 002-x.md | done | GREEN | Reports/002.md (ok) |"


def test_repair_maps_a_red_verdict_in_the_shifted_cell_to_failed() -> None:
    line = "| 005 | 005-r.md | RED | Reports/005.md |"
    assert repair_queue_row(line) == "| 005 | 005-r.md | failed | RED | Reports/005.md |"


def test_repair_returns_empty_for_a_row_it_cannot_repair() -> None:
    assert repair_queue_row("| 006 | 006-q.md | todo | later | x |") == ""


@pytest.fixture
def tasks_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "tasks"
    folder.mkdir()
    (folder / "001-foo.md").write_text("spec", encoding="utf-8")
    return folder


def test_valid_row_with_known_status_and_existing_spec(tasks_dir: Path) -> None:
    assert is_queue_row_valid("| 001 | 001-foo.md | todo |  |  |", tasks_dir) is True


def test_unknown_status_is_rejected(tasks_dir: Path) -> None:
    assert is_queue_row_valid("| 001 | 001-foo.md | bogus |  |  |", tasks_dir) is False


def test_row_whose_spec_file_is_missing_is_rejected(tasks_dir: Path) -> None:
    assert is_queue_row_valid("| 007 | 007-missing.md | todo |  |  |", tasks_dir) is False
