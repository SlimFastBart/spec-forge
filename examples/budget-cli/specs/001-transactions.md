# Task 001: read transactions from CSV

Status: todo   Model: sonnet   Turns: 40

## Goal
Turn the text of a bank CSV export into typed transactions. This is the first step of a small personal budget tool.

## Scope
- `budget/transactions.py` (new): `Transaction` (frozen dataclass: `date: datetime.date`, `description: str`,
  `amount: decimal.Decimal`) and `parse_csv(text: str) -> list[Transaction]`
- `tests/test_transactions.py` (new)

## Do not touch
- everything else (`data/`, `pyproject.toml`, existing tests)

## Acceptance criteria
1. The first non-empty line is a header with the columns `date`, `description`, `amount` (any letter case, any order);
   a missing column raises `ValueError` whose message names the missing column.
2. `date` is an ISO date (`2026-01-03`); `amount` is a decimal with a dot (`-54.20`) and becomes a `Decimal` that keeps
   its digits (`Decimal("-54.20")`, never a float).
3. Rows come back in file order; completely blank lines are skipped.
4. A row with a bad date or amount raises `ValueError` whose message contains the line number (the header is line 1).
5. Descriptions may be quoted and may contain a comma: `"Cafe, Main St"` is one description.

## Tests
Each criterion has its own test in `tests/test_transactions.py`. Use the standard `csv` module, no other packages.
