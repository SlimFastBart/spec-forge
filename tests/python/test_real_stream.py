"""A real `claude -p --output-format stream-json` log (an authentication error), as the parsers must read it
(DECISIONS 113). Recorded with Claude Code 2.1.336."""

from pathlib import Path

from spec_forge.review import final_result_text
from spec_forge.runner import count_turns

LOG = (Path(__file__).parent / "fixtures" / "real_stream_auth_error.jsonl").read_text(encoding="utf-8").splitlines()


def test_the_turn_count_reads_the_real_message_id() -> None:
    assert count_turns(LOG) == 1


def test_an_error_result_is_not_taken_as_the_sessions_reply() -> None:
    assert final_result_text(LOG) == ""


def test_a_good_result_is_still_the_reply() -> None:
    ok = '{"type": "result", "subtype": "success", "is_error": false, "result": "Review: PASS"}'
    assert final_result_text([*LOG, ok]) == "Review: PASS"
