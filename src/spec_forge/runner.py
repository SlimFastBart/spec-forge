"""Watcher slice 5: the builder command line, turn count, and a run that writes its log.

Port of the claude call in core/agent.ps1 (-p, --model, --permission-mode, --output-format stream-json,
--verbose, --max-turns) and of the turn count in core/brief_lib.ps1 (one distinct message id = one turn).
The turn count reads the message id at event["message"]["id"]; check it against a real log before relying
on it (DECISIONS 027). The executable is passed as the first element of argv; no shell is used.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Iterable, Sequence
from pathlib import Path


def builder_args(
    prompt: str,
    model: str,
    permission_mode: str,
    max_turns: int | None = None,
    allowed_tools: Sequence[str] = (),
) -> list[str]:
    args = [
        "-p",
        prompt,
        "--model",
        model,
        "--permission-mode",
        permission_mode,
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    if max_turns is not None:
        args += ["--max-turns", str(max_turns)]
    if allowed_tools:
        args += [
            "--allowedTools",
            ",".join(allowed_tools),
        ]  # headless: what is not allowed is refused
    return args


def count_turns(lines: Iterable[str]) -> int:
    """Assistant turns in a stream-json log: one distinct message id is one turn; a line without an id is one turn."""
    seen: set[str] = set()
    turns = 0
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") != "assistant":
            continue
        message = event.get("message")
        message_id = message.get("id") if isinstance(message, dict) else None
        if message_id is None:
            turns += 1
        elif message_id not in seen:
            seen.add(message_id)
            turns += 1
    return turns


def kill_tree(process: subprocess.Popen[str]) -> None:
    """Stop the process and everything it started: taskkill /T on Windows, the process group elsewhere."""
    if sys.platform == "win32":  # mypy narrows on sys.platform, not on os.name
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False, timeout=30)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()


def run_to_log(argv: Sequence[str], log: Path, cwd: Path | None = None, timeout: float | None = None) -> int:
    """Run argv, copy its output (stdout and stderr) line by line into log as it comes, return the exit code.
    With a timeout (seconds) the process is killed when it runs longer: the log gets a line saying so and the exit
    code is 124 (DECISIONS 133)."""
    timed_out = threading.Event()
    with log.open("w", encoding="utf-8") as handle:
        process = subprocess.Popen(
            list(argv),
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=os.name != "nt",  # its own process group, so the whole tree can be stopped
        )
        assert process.stdout is not None

        def stop() -> None:
            timed_out.set()
            kill_tree(process)

        timer = threading.Timer(timeout, stop) if timeout else None
        if timer is not None:
            timer.start()
        try:
            for line in process.stdout:
                handle.write(line)
                handle.flush()
            code = process.wait()
        finally:
            if timer is not None:
                timer.cancel()
        if timed_out.is_set():
            handle.write(f"spec-forge: stopped after {timeout:g} seconds (time limit)\n")
            return 124
        return code
