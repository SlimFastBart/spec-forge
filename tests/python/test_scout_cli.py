"""The scout command (DECISIONS 116): lookup first, a stub model on a miss, write-back, refresh, dry run."""

import json
import subprocess
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.scout import ScoutPaths
from spec_forge.scout_cli import DEFAULT_PATHS, main, run_scout, scout_command

NOW = datetime(2026, 12, 4, 14, 30, 0)


def repo(path: Path) -> Path:
    (path / "src").mkdir(parents=True)
    (path / "src" / "shop.py").write_text("def roll_price():\n    return 3\n", encoding="utf-8")
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(path), *cmd], check=True)
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@x.invalid", "commit", "-q", "-m", "base"],
        check=True,
    )
    return path


class Stub:
    """A fake claude: writes one result event into the log and remembers the argv it was given."""

    def __init__(self, answer: str, subtype: str = "success") -> None:
        self.answer, self.subtype = answer, subtype
        self.seen: list[list[str]] = []

    def __call__(self, argv: Sequence[str], log: Path) -> int:
        self.seen.append(list(argv))
        event = {"type": "result", "subtype": self.subtype, "is_error": False, "result": self.answer, "num_turns": 3}
        log.write_text(json.dumps(event) + "\n", encoding="utf-8")
        return 0


def test_command_is_haiku_read_only_and_writes_only_to_knowledge() -> None:
    cmd = scout_command("question", "where is x", "abc1234", DEFAULT_PATHS)
    assert cmd.args[:2] == ["--model", "haiku"]
    assert "Bash" in cmd.args[cmd.args.index("--disallowedTools") + 1]
    assert "Write(Docs/Knowledge/**)" in cmd.args[cmd.args.index("--allowedTools") + 1]
    assert cmd.args[cmd.args.index("--max-turns") + 1] == "20"
    assert scout_command("refresh", "a.py", "abc", DEFAULT_PATHS).args[5] == "14"
    assert "Question: where is x" in cmd.prompt


def test_a_miss_asks_the_model_and_writes_the_answer_back(tmp_path: Path) -> None:
    root = repo(tmp_path / "p")
    run_agent = Stub("src/shop.py:1-2 | roll_price | the reroll price of the shop")
    printed: list[str] = []
    code = run_scout(
        root, question="where does the shop roll its reroll price", run_agent=run_agent, now=NOW, out=printed.append
    )
    assert code == 0
    assert any("lines written 1 of 1" in line for line in printed)
    assert "roll_price" in (root / "Docs/Knowledge/scout.md").read_text(encoding="utf-8")
    assert (root / "Docs/Reports/scout_calls.tsv").read_text(encoding="utf-8").split("\t")[-1].strip() == "ok"
    # the same question again is answered from the knowledge base, no model call
    again = Stub("")
    printed.clear()
    assert (
        run_scout(
            root, question="where does the shop roll its reroll price", run_agent=again, now=NOW, out=printed.append
        )
        == 0
    )
    assert not again.seen
    assert printed and "src/shop.py" in printed[0]
    assert (root / "Docs/Reports/scout_calls.tsv").read_text(encoding="utf-8").strip().endswith("kb")


def test_an_answer_without_a_location_is_a_failed_call(tmp_path: Path) -> None:
    root = repo(tmp_path / "p")
    printed: list[str] = []
    code = run_scout(root, question="where is the thing", run_agent=Stub("I do not know"), now=NOW, out=printed.append)
    assert code == 1
    assert any("format" in line for line in printed)


def test_refresh_runs_the_model_and_needs_no_format(tmp_path: Path) -> None:
    root = repo(tmp_path / "p")
    run_agent = Stub("updated scout.md")
    assert run_scout(root, refresh="src/shop.py", run_agent=run_agent, now=NOW, out=lambda _: None) == 0
    assert "Files changed by the last task: src/shop.py" in run_agent.seen[0][2]


def test_the_turn_limit_is_a_partial_answer(tmp_path: Path) -> None:
    root = repo(tmp_path / "p")
    code = run_scout(root, question="where is zzzz", run_agent=Stub("", "error_max_turns"), now=NOW, out=lambda _: None)
    assert code == 0


def test_dry_run_show_and_bad_path(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path / "p")
    assert main(["--root", str(root), "-q", "where is x", "--dry-run"]) == 0
    assert main(["--root", str(root), "--show", "src/shop.py"]) == 0
    assert main(["--root", str(root), "--show", "../etc/passwd"]) == 2
    assert main(["--root", str(root)]) == 2
    text = capfd.readouterr().out
    assert "DRYRUN: claude -p <scout prompt> --model haiku" in text and "def roll_price" in text and "bad path" in text


def test_section_index_and_stale_report_make_no_model_call(tmp_path: Path) -> None:
    root = repo(tmp_path / "p")
    assert main(["--root", str(root), "--section-index"]) == 0
    assert main(["--root", str(root), "--stale-report"]) == 0
    assert (root / ScoutPaths(Path("Docs/Knowledge"), Path("x"), Path("y")).reports / "scout-stale.md").exists()


def test_a_busy_knowledge_lock_stops_the_call_without_a_model_run(tmp_path: Path) -> None:
    import os
    import time

    root = repo(tmp_path / "p")
    lock = root / "Docs/Reports/scout.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"project": "scout", "pid": os.getpid(), "started": time.time()}), encoding="utf-8")
    agent = Stub("src/shop.py:1 | roll_price | x")
    printed: list[str] = []
    code = run_scout(root, question="where is zzzz", run_agent=agent, now=NOW, out=printed.append, lock_wait=0.0)
    assert code == 1 and not agent.seen
    assert any("locked by another scout" in line for line in printed)


def test_the_lock_is_released_after_a_call(tmp_path: Path) -> None:
    root = repo(tmp_path / "p")
    run_scout(root, refresh="src/shop.py", run_agent=Stub("ok"), now=NOW, out=lambda _: None)
    assert not (root / "Docs/Reports/scout.lock").exists()


def test_a_job_refreshes_the_knowledge_for_the_files_it_changed(tmp_path: Path) -> None:
    from spec_forge.job_review import save_job_base
    from spec_forge.scout_cli import refresh_after_job

    root = repo(tmp_path / "p")
    (root / "Docs/Knowledge").mkdir(parents=True)
    (root / "Docs/Reports").mkdir(parents=True)
    base = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    save_job_base(root / "Docs/Reports", "005", base)
    (root / "src/new.py").write_text("x = 1\n", encoding="utf-8")
    ident = ["-c", "user.name=t", "-c", "user.email=t@x.invalid"]
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(root), *ident, "commit", "-q", "-m", "job"], check=True)
    agent = Stub("updated")
    assert refresh_after_job(root, "005", agent, now=NOW)
    assert "Files changed by the last task: src/new.py." in agent.seen[0][2]


def test_no_knowledge_folder_or_no_changed_files_means_no_refresh(tmp_path: Path) -> None:
    from spec_forge.scout_cli import refresh_after_job

    root = repo(tmp_path / "p")
    agent = Stub("updated")
    assert not refresh_after_job(root, "005", agent, now=NOW)
    (root / "Docs/Knowledge").mkdir(parents=True)
    assert not refresh_after_job(root, "005", agent, now=NOW)  # no job base record
    assert not agent.seen
