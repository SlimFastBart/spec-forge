"""Lock files: one file per project, created atomically, taken over after a timeout."""

from pathlib import Path

from spec_forge.locks import Owner, acquire, count_fresh, read_owner, release


def owner(project: str = "alpha", pid: int = 1, started: float = 1000.0) -> Owner:
    return Owner(project=project, pid=pid, started=started)


def test_acquire_creates_the_lock_and_a_second_acquire_fails(tmp_path: Path) -> None:
    path = tmp_path / "alpha.lock"
    assert acquire(path, owner(), stale_after=600, now=1000.0)
    assert read_owner(path) == owner()
    assert not acquire(path, owner(pid=2), stale_after=600, now=1100.0)


def test_a_lock_older_than_the_timeout_is_taken_over(tmp_path: Path) -> None:
    path = tmp_path / "alpha.lock"
    assert acquire(path, owner(started=0.0), stale_after=600, now=0.0)
    assert acquire(path, owner(pid=2, started=1000.0), stale_after=600, now=1000.0)
    assert read_owner(path) == owner(pid=2, started=1000.0)


def test_an_unreadable_lock_counts_as_stale(tmp_path: Path) -> None:
    path = tmp_path / "alpha.lock"
    path.write_text("not json", encoding="utf-8")
    assert acquire(path, owner(pid=2, started=1000.0), stale_after=600, now=1000.0)


def test_release_only_removes_the_owners_lock(tmp_path: Path) -> None:
    path = tmp_path / "alpha.lock"
    assert acquire(path, owner(), stale_after=600, now=1000.0)
    assert not release(path, owner(pid=2))
    assert path.exists()
    assert release(path, owner())
    assert not path.exists()


def test_count_fresh_ignores_stale_locks(tmp_path: Path) -> None:
    assert acquire(tmp_path / "alpha.lock", owner("alpha", started=1000.0), stale_after=600, now=1000.0)
    assert acquire(tmp_path / "beta.lock", owner("beta", pid=2, started=0.0), stale_after=600, now=0.0)
    assert count_fresh(tmp_path, now=1100.0, stale_after=600) == 1
