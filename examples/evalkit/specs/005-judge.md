# Task 005: LLM as judge

Status: todo   Model: sonnet   Turns: 45

## Goal
Let a second model grade answers against a rubric, as one more kind of check. Tasks 001 to 004 exist and are merged. The judge is an ordinary `Model`.

## Scope
- `evalkit/judge.py` (new): `build_judge_prompt(question: str, answer: str, rubric: str) -> str`;
  `parse_judgement(text: str) -> tuple[int, str]`;
  `judge_answer(model: Model, question: str, answer: str, rubric: str, min_score: int = 4) -> CheckResult`
- `evalkit/runner.py`: `run_suite` gets an optional `judge: Model | None = None`; a check `{"type": "judge", "rubric": "...", "min_score": 4}` is handled with it
- `tests/test_judge.py` (new), and tests for the runner change in `tests/test_runner.py`

## Do not touch
- `evalkit/checks.py`, `evalkit/cases.py`, `evalkit/models.py`

## Acceptance criteria
1. The judge prompt contains the question, the answer and the rubric, each in its own clearly labelled block, and tells the judge to reply with a line `SCORE: <1-5>` followed by a line `REASON: <one sentence>`.
2. `parse_judgement` finds the score and reason in a reply, whatever the letter case, ignoring text before and after; the last `SCORE:` line wins.
3. A reply without a score, or with a score outside 1 to 5, raises `ValueError`.
4. `judge_answer` passes when the score is at least `min_score`; the detail is `score N/5: REASON`.
5. When the judge model raises `ModelError` or its reply cannot be parsed, `judge_answer` returns a failed result whose detail says the judge failed (it does not raise).
6. In `run_suite`, a `judge` check without a `judge` model gives a failed result with the detail "no judge model configured"; with one, it is graded by `judge_answer` using the case prompt as question.
7. A judge check missing `rubric` fails with a clear detail.

## Tests
Each criterion has its own test; the judge is a `FakeModel`.
