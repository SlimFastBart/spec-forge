"""One analysis run: the command, and what the tracker gets afterwards (DECISIONS 048).

Port of Invoke-Analyze's core steps (core/agent.ps1, Complete-Analysis). The model is replaced by a fake command in
the tests; the real command is the builder command from the settings, as for builds.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from spec_forge.analysis_run import analysis_argv, finish_analysis, run_analysis

NOW = datetime(2026, 12, 3, 23, 45, 0)
READY = "---\nflow: ready\n---\n## Proposed spec\n```\n# t\n```\n"
ASKS = "---\nflow: needs-answers\n---\n## Questions\n1. Which? (default: A)\n"


def tracker(tmp_path: Path) -> Path:
    path = tmp_path / "Tracker.json"
    path.write_text(
        json.dumps(
            {"version": 1, "items": [{"id": "a10", "kind": "fix", "area": "ui", "title": "Fix", "status": "todo"}]}
        ),
        encoding="utf-8",
    )
    return path


def item(path: Path) -> dict[str, object]:
    return next(entry for entry in json.loads(path.read_text(encoding="utf-8"))["items"] if entry["id"] == "a10")


def test_the_command_may_write_only_the_drafts_and_may_not_run_bash() -> None:
    argv = analysis_argv("a10", tasks_rel="Docs/Tasks", model="sonnet", builder_cmd=["claude"])
    assert argv[:2] == ["claude", "-p"]
    assert "--model" in argv and argv[argv.index("--model") + 1] == "sonnet"
    allowed = argv[argv.index("--allowedTools") + 1]
    assert allowed == "Read,Grep,Glob,Write(Docs/Tasks/drafts/**),Edit(Docs/Tasks/drafts/**)"
    assert argv[argv.index("--disallowedTools") + 1] == "Bash"


def test_a_ready_draft_sets_ready_and_the_draft_path(tmp_path: Path) -> None:
    path = tracker(tmp_path)
    draft = tmp_path / "a10-analysis.md"
    draft.write_text(READY, encoding="utf-8")
    flow = finish_analysis(path, tmp_path / "state.lock", "a10", draft, "Docs/Tasks", 0, 2, NOW)
    assert flow == "ready"
    assert item(path)["flow"] == "ready"
    assert item(path)["analysis"] == "Docs/Tasks/drafts/a10-analysis.md"
    assert item(path).get("question_count", 0) == 0


def test_a_draft_with_questions_counts_them(tmp_path: Path) -> None:
    path = tracker(tmp_path)
    draft = tmp_path / "a10-analysis.md"
    draft.write_text(ASKS, encoding="utf-8")
    assert finish_analysis(path, tmp_path / "state.lock", "a10", draft, "Docs/Tasks", 0, 2, NOW) == "needs-answers"
    assert item(path)["question_count"] == 1


def test_a_missing_draft_fails_the_analysis_with_a_note(tmp_path: Path) -> None:
    path = tracker(tmp_path)
    flow = finish_analysis(path, tmp_path / "state.lock", "a10", tmp_path / "none.md", "Docs/Tasks", 0, 2, NOW)
    assert flow == "idea"
    assert item(path).get("flow", "idea") == "idea"
    assert "analysis failed" in str(item(path)["note"])


def test_a_run_with_a_fake_model_that_writes_a_draft_ends_ready(tmp_path: Path) -> None:
    path = tracker(tmp_path)
    draft = tmp_path / "a10-analysis.md"
    writer = tmp_path / "fake_model.py"
    writer.write_text(
        f"import pathlib, sys\npathlib.Path({str(draft)!r}).write_text({READY!r}, encoding='utf-8')\n",
        encoding="utf-8",
    )
    flow = run_analysis(
        item_id="a10",
        tracker=path,
        lock=tmp_path / "state.lock",
        draft=draft,
        tasks_rel="Docs/Tasks",
        model="sonnet",
        builder_cmd=[sys.executable, str(writer)],
        answer_rounds=0,
        max_rounds=2,
        now=NOW,
        cwd=tmp_path,
        log=tmp_path / "analyze-a10.log",
    )
    assert flow == "ready"
    assert item(path)["flow"] == "ready"
