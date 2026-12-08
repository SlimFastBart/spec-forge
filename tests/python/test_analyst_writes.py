"""The analyst may write only its own draft and questions file; anything else stops it (DECISIONS 049).

Port of Get-AnalystWrites, Get-DisallowedAnalystWrites and Format-AnalysisStopNote
(core/agent.ps1, core/dispatch_lib.ps1).
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from spec_forge.analysis_run import run_analysis
from spec_forge.analyst_writes import analyst_writes, disallowed_writes, stop_note

NOW = datetime(2026, 12, 4, 0, 5, 0)


def tool_line(name: str, **inp: str) -> str:
    return json.dumps({"message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}})


def test_write_edit_and_notebook_paths_are_found_and_other_tools_ignored() -> None:
    lines = [
        tool_line("Read", file_path="src/a.gd"),
        tool_line("Write", file_path="Docs/Tasks/drafts/a10-analysis.md"),
        tool_line("Edit", file_path="src/b.gd"),
        tool_line("NotebookEdit", notebook_path="n.ipynb"),
        "not json at all",
        '{"message": {"content": [{"type": "text", "text": "Write this"}]}}',
    ]
    assert analyst_writes(lines) == ["Docs/Tasks/drafts/a10-analysis.md", "src/b.gd", "n.ipynb"]


def test_the_own_draft_and_its_questions_file_are_allowed() -> None:
    paths = [
        "Docs/Tasks/drafts/a10-analysis.md",
        "Docs\\Tasks\\drafts\\a10-analysis.md",
        "Docs/Tasks/drafts/a10.questions-1.md",
    ]
    assert disallowed_writes(paths, "a10") == []


def test_other_files_and_other_items_are_disallowed() -> None:
    paths = ["src/x.py", "Docs/Tasks/drafts/b11-analysis.md", "Docs/Tasks/QUEUE.md"]
    assert disallowed_writes(paths, "a10") == paths


def test_the_stop_note_names_the_files_and_is_cut_at_900() -> None:
    assert stop_note(["src/x.py"]) == "analysis stopped: it changed files outside drafts: src/x.py"
    assert len(stop_note(["f" * 2000])) == 900


def test_an_analysis_that_writes_outside_drafts_stops_as_idea(tmp_path: Path) -> None:
    tracker = tmp_path / "Tracker.json"
    tracker.write_text(
        json.dumps(
            {"version": 1, "items": [{"id": "a10", "kind": "fix", "area": "ui", "title": "Fix", "status": "todo"}]}
        ),
        encoding="utf-8",
    )
    draft = tmp_path / "a10-analysis.md"
    writer = tmp_path / "fake_model.py"
    script = (
        "import json, pathlib\n"
        "call = {'type': 'tool_use', 'name': 'Write', 'input': {'file_path': 'src/x.py'}}\n"
        "record = {'message': {'content': [call]}}\n"
        "print(json.dumps(record))\n"
        f"pathlib.Path({str(draft)!r}).write_text('---\\nflow: ready\\n---\\n', encoding='utf-8')\n"
    )
    writer.write_text(script, encoding="utf-8")
    flow = run_analysis(
        item_id="a10",
        tracker=tracker,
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
    assert flow == "idea"
    saved = json.loads(tracker.read_text(encoding="utf-8"))["items"][0]
    assert saved["note"] == "analysis stopped: it changed files outside drafts: src/x.py"
    assert saved.get("flow", "idea") == "idea"
