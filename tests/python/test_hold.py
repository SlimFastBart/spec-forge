"""Hold and release of a job's run file (DECISIONS 036). Port of the file part of Set-QueueRowStatus."""

from pathlib import Path

import pytest

from spec_forge.hold import HoldError, set_job_status
from spec_forge.inbox import list_jobs


def make_inbox(tmp_path: Path, *jobs: str) -> Path:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for job in jobs:
        (inbox / f"{job}.run").write_text("", encoding="utf-8")
    return inbox


def test_hold_moves_the_run_file_into_held(tmp_path: Path) -> None:
    inbox = make_inbox(tmp_path, "012")
    assert set_job_status(inbox, "012", "hold", running=None) == "inbox/012.run -> inbox/held/"
    assert (inbox / "held" / "012.run").exists()
    assert not (inbox / "012.run").exists()


def test_a_held_job_is_not_listed_for_the_lane(tmp_path: Path) -> None:
    inbox = make_inbox(tmp_path, "012", "013")
    set_job_status(inbox, "012", "hold", running=None)
    assert list_jobs(inbox, "builder") == ["013"]


def test_release_moves_the_run_file_back(tmp_path: Path) -> None:
    inbox = make_inbox(tmp_path, "012")
    set_job_status(inbox, "012", "hold", running=None)
    assert set_job_status(inbox, "012", "todo", running=None) == "inbox/held -> inbox/"
    assert (inbox / "012.run").exists()
    assert list_jobs(inbox, "builder") == ["012"]


def test_hold_without_a_run_file_changes_nothing(tmp_path: Path) -> None:
    inbox = make_inbox(tmp_path)
    assert set_job_status(inbox, "012", "hold", running=None) == ""
    assert not (inbox / "held").exists()


def test_the_running_job_cannot_be_held(tmp_path: Path) -> None:
    inbox = make_inbox(tmp_path, "012")
    with pytest.raises(HoldError, match="running"):
        set_job_status(inbox, "012", "hold", running="012")
    assert (inbox / "012.run").exists()


@pytest.mark.parametrize("job", ["12", "0121", "abc", "../012"])
def test_a_job_number_must_be_three_digits(tmp_path: Path, job: str) -> None:
    with pytest.raises(HoldError):
        set_job_status(make_inbox(tmp_path), job, "hold", running=None)


def test_only_todo_and_hold_are_accepted(tmp_path: Path) -> None:
    with pytest.raises(HoldError):
        set_job_status(make_inbox(tmp_path), "012", "done", running=None)
