"""Watcher slice 3: inbox reading, pause files, FORCE, and the next job for a lane (DECISIONS 025)."""

from pathlib import Path

from spec_forge.inbox import force_requested, is_paused, list_jobs, next_job, rejected_jobs


def touch(folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("", encoding="utf-8")


def test_pause_file_stops_the_builder_lane_only_for_pause(tmp_path: Path) -> None:
    touch(tmp_path, "PAUSE")
    assert is_paused(tmp_path, "builder")
    assert is_paused(tmp_path, "drafts")


def test_pause_drafts_stops_only_the_drafts_lane(tmp_path: Path) -> None:
    touch(tmp_path, "PAUSE-DRAFTS")
    assert not is_paused(tmp_path, "builder")
    assert is_paused(tmp_path, "drafts")


def test_no_pause_file_means_running(tmp_path: Path) -> None:
    assert not is_paused(tmp_path, "builder")


def test_a_lane_lists_only_its_own_run_files_not_subfolders(tmp_path: Path) -> None:
    for name in ["012.run", "batch.run", "analyze-g23.run", "notes.txt"]:
        touch(tmp_path, name)
    touch(tmp_path / "done", "001.run")
    assert list_jobs(tmp_path, "builder") == ["012", "batch"]
    assert list_jobs(tmp_path, "drafts") == ["analyze-g23"]


def test_unknown_run_files_are_reported_as_rejected(tmp_path: Path) -> None:
    touch(tmp_path, "notes.run")
    assert rejected_jobs(tmp_path) == ["notes"]


def test_the_next_job_follows_the_queue_order(tmp_path: Path) -> None:
    for name in ["003.run", "012.run", "batch.run"]:
        touch(tmp_path, name)
    assert next_job(tmp_path, "builder", queue_order=["012"], priority={}) == "012"
    assert next_job(tmp_path, "drafts", queue_order=[], priority={}) is None


def test_force_is_a_file_in_the_inbox(tmp_path: Path) -> None:
    assert not force_requested(tmp_path)
    touch(tmp_path, "FORCE")
    assert force_requested(tmp_path)
