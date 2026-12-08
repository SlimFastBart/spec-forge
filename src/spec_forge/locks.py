"""Lock files: one file per project, created atomically, taken over after a timeout.

A lock is a JSON file that names its owner (project, pid, start time in Unix seconds). Creation
uses O_CREAT | O_EXCL, which fails when the file exists. A lock older than stale_after seconds, or
one that cannot be read, is treated as left behind by a crash and may be taken over.

Known limitation (DECISIONS 017): two processes that find the same stale lock at the same moment
can both remove it. The coordinator is the only process that takes these locks, so this does not
happen in this design.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Owner:
    project: str
    pid: int
    started: float


def read_owner(path: Path) -> Owner | None:
    """The owner recorded in the lock, None if there is no lock. An unreadable lock reads as started at 0."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        data = json.loads(raw)
        return Owner(project=str(data["project"]), pid=int(data["pid"]), started=float(data["started"]))
    except (ValueError, KeyError, TypeError):
        return Owner(project="?", pid=0, started=0.0)


def is_fresh(path: Path, now: float, stale_after: float) -> bool:
    owner = read_owner(path)
    return owner is not None and now - owner.started <= stale_after


def acquire(path: Path, owner: Owner, stale_after: float, now: float) -> bool:
    """Take the lock for owner. False when a fresh lock is held by someone else."""
    for _ in range(3):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            current = read_owner(path)
            if current is None:
                continue
            if now - current.started <= stale_after:
                return False
            path.unlink(missing_ok=True)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(owner)))
        return True
    return False


def release(path: Path, owner: Owner) -> bool:
    """Remove the lock only if owner still holds it. Returns whether it was removed."""
    current = read_owner(path)
    if current is None or current != owner:
        return False
    path.unlink(missing_ok=True)
    return True


def count_fresh(lock_dir: Path, now: float, stale_after: float) -> int:
    return sum(1 for path in lock_dir.glob("*.lock") if is_fresh(path, now, stale_after))


class StateLockTimeout(RuntimeError):
    """The state lock stayed held by another writer until the timeout."""


@contextmanager
def state_lock(
    path: Path,
    owner_name: str,
    timeout: float = 15.0,
    stale_after: float = 30.0,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
) -> Iterator[None]:
    """Hold the shared state lock while the block runs (DECISIONS 051). Waits up to timeout seconds for a
    fresh lock to go, then raises StateLockTimeout. The lock is released in every case."""
    deadline = clock() + timeout
    while True:
        now = clock()
        owner = Owner(project=owner_name, pid=os.getpid(), started=now)
        if acquire(path, owner, stale_after=stale_after, now=now):
            break
        if clock() >= deadline:
            raise StateLockTimeout(f"state lock {path.name} is held by another writer")
        sleep(0.2)
    try:
        yield
    finally:
        release(path, owner)
