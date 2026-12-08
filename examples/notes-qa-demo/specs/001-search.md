# Task 001: search the notes

Status: todo   Model: sonnet   Turns: 30

## Goal
Answer "which notes mention X": a keyword search over a list of notes, best match first.

## Scope
- `notes_qa/search.py` (new): `search(notes: list[Note], query: str) -> list[Note]`
- `tests/test_search.py` (new)

## Do not touch
- `notes_qa/notes.py` and `tests/test_notes.py`

## Acceptance criteria
1. A note matches when every word of the query appears in its title or body, ignoring case.
2. Results are ordered by how often the query words occur in the note (title words count double), best first; ties keep the input order.
3. An empty or blank query returns an empty list.
4. `search` does not change the list it is given.

## Tests
Each criterion has its own test in `tests/test_search.py`.
