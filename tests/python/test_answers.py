"""Owner answers to open questions: the round count and the save (DECISIONS 054).

Port of Get-AnswerRounds and Save-Answers (core/dispatch_lib.ps1). The free-text comment (Add-DraftComment) is not
ported yet and is not accepted here."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.answers import AnswerError, answer_rounds, save_answers

NOW = datetime(2026, 12, 4, 1, 0, 0)


def tracker(tmp_path: Path, flow: str) -> Path:
    path = tmp_path / "Tracker.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "items": [{"id": "a10", "kind": "fix", "area": "ui", "title": "Fix", "status": "todo", "flow": flow}],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_no_answers_file_means_no_rounds(tmp_path: Path) -> None:
    assert answer_rounds(tmp_path, "a10") == 0


def test_each_round_heading_counts_once(tmp_path: Path) -> None:
    (tmp_path / "a10.answers.md").write_text(
        "## Round 1\n1. A\n\n## Round 2\n1. B\n\nnote ## Round 9 in text\n", encoding="utf-8"
    )
    assert answer_rounds(tmp_path, "a10") == 2


def test_saving_answers_appends_a_round_and_restarts_the_analysis(tmp_path: Path) -> None:
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    path = tracker(tmp_path, "needs-answers")
    save_answers(
        drafts=drafts,
        inbox=tmp_path / "inbox",
        tracker=path,
        lock=tmp_path / "state.lock",
        item_id="a10",
        answers=["small", "keep it"],
        now=NOW,
    )
    text = (drafts / "a10.answers.md").read_text(encoding="utf-8")
    assert text == "## Round 1\n1. small\n2. keep it\n\n"
    assert (tmp_path / "inbox" / "analyze-a10.run").exists()
    saved = json.loads(path.read_text(encoding="utf-8"))["items"][0]
    assert saved["flow"] == "analysing"
    assert answer_rounds(drafts, "a10") == 1


@pytest.mark.parametrize(
    ("flow", "answers", "message"),
    [
        ("needs-answers", [], "bad answers"),
        ("needs-answers", ["x"] * 21, "bad answers"),
        ("needs-answers", ["y" * 501], "answer too long"),
        ("ready", ["ok"], "not waiting for answers"),
    ],
)
def test_bad_answers_or_a_wrong_flow_change_nothing(
    tmp_path: Path, flow: str, answers: list[str], message: str
) -> None:
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    path = tracker(tmp_path, flow)
    before = path.read_text(encoding="utf-8")
    with pytest.raises(AnswerError, match=message):
        save_answers(
            drafts=drafts,
            inbox=tmp_path / "inbox",
            tracker=path,
            lock=tmp_path / "state.lock",
            item_id="a10",
            answers=answers,
            now=NOW,
        )
    assert path.read_text(encoding="utf-8") == before
    assert not (drafts / "a10.answers.md").exists()
