import os
from pathlib import Path

from spec_forge.runner_lock import drop, pid_alive, take


def test_a_free_lock_is_taken_and_names_the_pid(tmp_path: Path) -> None:
    lock = tmp_path / "runner.lock"
    assert take(lock, 111) is None
    assert lock.read_text(encoding="utf-8").strip() == "111"


def test_a_lock_held_by_a_live_runner_is_refused_with_its_pid(tmp_path: Path) -> None:
    lock = tmp_path / "runner.lock"
    lock.write_text("222\n", encoding="utf-8")
    assert take(lock, 111, alive=lambda pid: True) == 222
    assert lock.read_text(encoding="utf-8").strip() == "222"


def test_a_lock_of_a_dead_runner_is_taken_over(tmp_path: Path) -> None:
    lock = tmp_path / "runner.lock"
    lock.write_text("222\n", encoding="utf-8")
    assert take(lock, 111, alive=lambda pid: False) is None
    assert lock.read_text(encoding="utf-8").strip() == "111"


def test_the_same_pid_may_take_its_own_lock_again(tmp_path: Path) -> None:
    lock = tmp_path / "runner.lock"
    lock.write_text("111\n", encoding="utf-8")
    assert take(lock, 111, alive=lambda pid: True) is None


def test_an_unreadable_lock_is_taken_over(tmp_path: Path) -> None:
    lock = tmp_path / "runner.lock"
    lock.write_text("not a pid", encoding="utf-8")
    assert take(lock, 111, alive=lambda pid: True) is None


def test_drop_removes_only_its_own_lock(tmp_path: Path) -> None:
    lock = tmp_path / "runner.lock"
    lock.write_text("222\n", encoding="utf-8")
    drop(lock, 111)
    assert lock.exists()
    drop(lock, 222)
    assert not lock.exists()


def test_this_process_is_alive_and_a_huge_pid_is_not() -> None:
    assert pid_alive(os.getpid())
    assert not pid_alive(0)
    assert not pid_alive(2**22 + 12345)
