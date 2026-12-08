"""Owner answers to an item's open questions (DECISIONS 054).

Port of Get-AnswerRounds and Save-Answers (core/dispatch_lib.ps1). A round is a '## Round N' heading in
drafts/<id>.answers.md. Saving a round appends it, sets the flow back to analysing and queues analyze-<id>.
The free-text comment is in comments.py (DECISIONS 055).
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from spec_forge.numbering import create_job_file
from spec_forge.tracker import TrackerError, read_tracker, update_item

MAX_ANSWERS = 20
MAX_ANSWER_LENGTH = 500
_ROUND = re.compile(r"^## Round \d+", re.MULTILINE)
_TRACKER_ID = re.compile(r"[a-z]\d{2,3}")


class AnswerError(ValueError):
    pass


def answer_rounds(drafts: Path, item_id: str) -> int:
    """How many rounds of answers the item has, from its answers file (0 when there is none)."""
    path = drafts / f"{item_id}.answers.md"
    if not path.exists():
        return 0
    return len(_ROUND.findall(path.read_bytes().decode("utf-8")))


def save_answers(
    drafts: Path,
    inbox: Path,
    tracker: Path,
    lock: Path,
    item_id: str,
    answers: list[str],
    now: datetime,
) -> None:
    """Append one round of answers, set the item back to analysing and queue its analysis. Refuses, with
    nothing written, when the answers are not 1 to 20 items of up to 500 characters, when the id is not valid,
    or when the item is not waiting for answers."""
    if not _TRACKER_ID.fullmatch(item_id):
        raise AnswerError("bad id")
    if not answers or len(answers) > MAX_ANSWERS:
        raise AnswerError("bad answers")
    if any(len(answer) > MAX_ANSWER_LENGTH for answer in answers):
        raise AnswerError(f"answer too long (max {MAX_ANSWER_LENGTH})")
    data = read_tracker(tracker)
    entry = next((item for item in data["items"] if item.get("id") == item_id), None)
    if entry is None:
        raise TrackerError("not found")
    if entry.get("flow", "idea") != "needs-answers":
        raise AnswerError(f"{item_id} is not waiting for answers")
    round_number = answer_rounds(drafts, item_id) + 1
    lines = [f"## Round {round_number}"]
    lines += [f"{number}. {' '.join(answer.split())}" for number, answer in enumerate(answers, start=1)]
    drafts.mkdir(parents=True, exist_ok=True)
    with (drafts / f"{item_id}.answers.md").open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n\n")
    update_item(tracker, item_id, {"flow": "analysing"}, lock=lock, now=now)
    create_job_file(inbox, f"analyze-{item_id}")
