"""Watcher slice 5: builder command line, turn count, and a run that writes its log (DECISIONS 027)."""

import sys
from pathlib import Path

from spec_forge.runner import builder_args, count_turns, run_to_log


def test_the_builder_arguments_match_the_watcher_call() -> None:
    args = builder_args("do it", "opus", "acceptEdits")
    assert args == [
        "-p",
        "do it",
        "--model",
        "opus",
        "--permission-mode",
        "acceptEdits",
        "--output-format",
        "stream-json",
        "--verbose",
    ]


def test_max_turns_is_added_when_given() -> None:
    args = builder_args("x", "haiku", "default", max_turns=45)
    assert args[-2:] == ["--max-turns", "45"]


def test_one_message_id_counts_as_one_turn() -> None:
    lines = [
        '{"type": "assistant", "message": {"id": "m1"}}',
        '{"type": "assistant", "message": {"id": "m1"}}',
        '{"type": "assistant", "message": {"id": "m2"}}',
        '{"type": "user", "message": {"id": "u1"}}',
        "not json",
    ]
    assert count_turns(lines) == 2


def test_an_assistant_line_without_an_id_counts_as_its_own_turn() -> None:
    assert count_turns(['{"type": "assistant"}', '{"type": "assistant"}']) == 2


def test_a_run_writes_every_output_line_to_its_log(tmp_path: Path) -> None:
    log = tmp_path / "run-012.log"
    code = run_to_log([sys.executable, "-c", "print('first'); print('second')"], log)
    assert code == 0
    assert log.read_text(encoding="utf-8").splitlines() == ["first", "second"]


def test_allowed_tools_become_one_flag_and_none_means_no_flag() -> None:
    args = builder_args("x", "sonnet", "acceptEdits", allowed_tools=["Bash(npm test:*)", "Bash(git status:*)"])
    assert args[args.index("--allowedTools") + 1] == "Bash(npm test:*),Bash(git status:*)"
    assert "--allowedTools" not in builder_args("x", "sonnet", "acceptEdits")


def test_a_run_over_its_time_limit_is_stopped_and_says_so_in_the_log(tmp_path: Path) -> None:
    log = tmp_path / "run-013.log"
    code = run_to_log([sys.executable, "-c", "import time; print('start', flush=True); time.sleep(30)"], log, timeout=1)
    assert code == 124
    text = log.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "start"
    assert "spec-forge: stopped after 1 seconds" in text


def test_a_run_inside_its_time_limit_is_untouched(tmp_path: Path) -> None:
    log = tmp_path / "run-014.log"
    assert run_to_log([sys.executable, "-c", "print('ok')"], log, timeout=30) == 0


def test_a_timeout_also_stops_the_children_of_the_process(tmp_path: Path) -> None:
    marker = tmp_path / "child-survived.txt"
    child = f"import time, pathlib; time.sleep(4); pathlib.Path(r'{marker}').write_text('alive')"
    parent = (
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "print('started', flush=True)\n"
        "time.sleep(60)\n"
    )
    log = tmp_path / "run-015.log"
    assert run_to_log([sys.executable, "-c", parent], log, timeout=1) == 124
    import time

    time.sleep(5)
    assert not marker.exists()
