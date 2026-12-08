"""One runner per project: a lock file that names the process that is taking jobs from the project's inbox.

Two runners on one project (a `spec-forge watch` left polling and a chain that starts another one) run two builders on
the same files (DECISIONS 145). The file holds the pid of the runner. A pid that is no longer alive means the runner
died and the lock may be taken over; the same pid taking it again (the coordinator runs several ticks in one process)
is allowed.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path


def pid_alive(pid: int) -> bool:
    """Whether a process with this pid exists. On Windows `os.kill(pid, 0)` would end the process, so ask the system."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined,unused-ignore]
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def take(path: Path, pid: int, alive: Callable[[int], bool] | None = None) -> int | None:
    """Take the lock for pid. Returns None when it is taken, else the pid of the live runner that holds it."""
    check = alive if alive is not None else pid_alive
    try:
        holder = int(path.read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        holder = 0
    if holder not in (0, pid) and check(holder):
        return holder
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{pid}\n", encoding="utf-8")
    return None


def drop(path: Path, pid: int) -> None:
    """Remove the lock when pid still holds it."""
    try:
        if int(path.read_text(encoding="utf-8").split()[0]) == pid:
            path.unlink(missing_ok=True)
    except (OSError, ValueError, IndexError):
        pass
