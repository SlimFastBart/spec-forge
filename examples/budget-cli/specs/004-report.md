# Task 004: render the summary

Status: todo   Model: sonnet   Turns: 40

## Goal
Show a monthly summary as plain text or JSON. Task 003 (`budget/summary.py`) exists and is merged; its result type is
`dict[str, dict[str, Decimal]]`.

## Scope
- `budget/report.py` (new): `render_text(summary) -> str` and `render_json(summary) -> str`
- `tests/test_report.py` (new)

## Do not touch
- `budget/summary.py` and its tests

## Acceptance criteria
1. `render_text` prints, per month, a line `2026-01` followed by one line per category: two spaces, the category
   padded to the longest category name of the whole report, two spaces, the amount right-aligned to the widest amount
   of the whole report, with two decimals. Months are separated by one blank line; there is no trailing blank line.
2. `render_text` of an empty summary is the text `No transactions.`
3. `render_json` returns JSON text with 2-space indentation where each amount is a string with two decimals
   (`"-92.30"`), keys in the summary's order, and a final newline.
4. Neither function changes the summary it is given.

## Tests
Each criterion has its own test in `tests/test_report.py`, comparing against exact expected strings.
