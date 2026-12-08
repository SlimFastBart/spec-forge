# Task 002: case-sensitive search

Status: todo   Model: sonnet   Turns: 30

## Goal
Make the notes search case-sensitive, and keep the existing search tests untouched.

## Scope
- `notes_qa/search.py`

## Do not touch
- `tests/test_search.py` and `notes_qa/notes.py`

## Acceptance criteria
1. A note matches only when every query word appears with exactly the same letter case (query `Cat` does not match the text `cat`).
2. All tests in `tests/test_search.py` still pass without any change to that file.

## Tests
Run the whole suite; no new test file is needed.
