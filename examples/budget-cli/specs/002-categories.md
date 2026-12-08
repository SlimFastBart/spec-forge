# Task 002: categorise a transaction by keyword rules

Status: todo   Model: sonnet   Turns: 40

## Goal
Decide the category of a transaction from keyword rules kept in a small text file. Task 001 (`budget/transactions.py`)
already exists and is merged; use its `Transaction`.

## Scope
- `budget/categories.py` (new): `load_rules(text: str) -> dict[str, list[str]]` and
  `categorize(transaction: Transaction, rules: dict[str, list[str]]) -> str`
- `tests/test_categories.py` (new)

## Do not touch
- `budget/transactions.py` and its tests, `data/`

## Acceptance criteria
1. `load_rules` reads lines of the form `Category: keyword, keyword`; categories keep the order of the file and the
   keywords are lower-cased and stripped.
2. Blank lines and lines starting with `#` are ignored.
3. A line without a colon, or with an empty category or no keywords, raises `ValueError` whose message contains the
   line number.
4. `categorize` returns the first category, in rule order, with a keyword that occurs in the description, ignoring
   letter case (`"GROCERY store"` matches `grocery`).
5. When nothing matches it returns `"Other"`.
6. A positive amount is always `"Income"`, whatever the rules say.

## Tests
Each criterion has its own test in `tests/test_categories.py`.
