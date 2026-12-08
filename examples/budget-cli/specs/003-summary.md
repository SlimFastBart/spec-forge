# Task 003: monthly summary

Status: todo   Model: sonnet   Turns: 40

## Goal
Add up transactions per month and category. Tasks 001 (`budget/transactions.py`) and 002 (`budget/categories.py`)
already exist and are merged.

## Scope
- `budget/summary.py` (new): `monthly_summary(transactions: Sequence[Transaction], rules: dict[str, list[str]]) -> dict[str, dict[str, Decimal]]`
- `tests/test_summary.py` (new)

## Do not touch
- `budget/transactions.py`, `budget/categories.py` and their tests

## Acceptance criteria
1. The outer keys are months as `YYYY-MM`, in ascending order.
2. The inner keys are categories (as `categorize` returns them); the values are the sum of the amounts of that month
   and category as `Decimal`, with exactly two decimal places (`Decimal("-92.30")`).
3. Inside a month the categories are ordered by their sum ascending (the biggest spending first); equal sums are
   ordered by category name.
4. A month with no transactions does not appear; an empty input gives `{}`.
5. The input list is not changed.

## Tests
Each criterion has its own test in `tests/test_summary.py`.
