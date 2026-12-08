"""Readers for QUEUE.md rows and the owner's verdict file (DECISIONS 040).

Port of Read-QueueRows (core/progress_lib.ps1, the row part) and Read-OwnerVerdicts (the REDO part).
"""

from pathlib import Path

from spec_forge.deps import QueueState
from spec_forge.queue_file import read_queue_states, read_redo

QUEUE = (
    "| Num | File | Status | Verdict | Note |\r\n"
    "|-----|------|--------|---------|------|\r\n"
    "| 012 | 012-a.md | todo |  |  |\r\n"
    "| 013 | 013-b.md | done | GREEN | Docs/Reports/013.md |\r\n"
    "| 014 | 014-c.md | failed | RED | Docs/Reports/014.md |\r\n"
    "not a row at all\r\n"
)


def test_rows_give_status_and_verdict_by_number(tmp_path: Path) -> None:
    queue = tmp_path / "QUEUE.md"
    queue.write_bytes(QUEUE.encode("utf-8"))
    assert read_queue_states(queue) == {
        "012": QueueState("todo", ""),
        "013": QueueState("done", "GREEN"),
        "014": QueueState("failed", "RED"),
    }


def test_a_missing_queue_file_gives_no_rows(tmp_path: Path) -> None:
    assert read_queue_states(tmp_path / "QUEUE.md") == {}


def test_the_last_verdict_for_a_number_wins_and_clear_removes_it(tmp_path: Path) -> None:
    verdicts = tmp_path / "owner_verdicts.txt"
    verdicts.write_text(
        "012 REDO 2026-12-01T10:00 too slow\n"
        "013 OK 2026-12-01T10:05\n"
        "012 CLEAR 2026-12-02T09:00\n"
        "014 REDO 2026-12-02T09:10 wrong button\n"
        "014 REDO 2026-12-02T09:20 again\n"
        "bad line\n",
        encoding="utf-8",
    )
    assert read_redo(verdicts) == {"014"}


def test_a_missing_verdict_file_means_no_redo(tmp_path: Path) -> None:
    assert read_redo(tmp_path / "owner_verdicts.txt") == set()
