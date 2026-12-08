# Task 009: reports

Status: todo   Model: sonnet   Turns: 45

## Goal
Turn a run, or a comparison, into something a person reads. Tasks 001 to 008 exist and are merged.

## Scope
- `evalkit/report.py` (new): `render_markdown(run: Run) -> str`, `render_comparison_markdown(comparison: Comparison, significant: bool) -> str`, `render_html(run: Run) -> str`
- `tests/test_report.py` (new)

## Do not touch
- the modules of tasks 001 to 008 and their tests

## Acceptance criteria
1. `render_markdown` starts with `# Run <run_id>`, then a line `Model: <model> | Cases: <n> | Passed: <k> (<percent>%) | 95% interval: <low>%-<high>%` (percent with one decimal; the interval from `wilson_interval`).
2. After that comes a table `| Case | Result | Seconds | Detail |` with one row per case in case order (all attempts of a case collapse to one row: PASS only if every attempt passed; the detail is the first failing check detail or the error; seconds is the mean of its attempts, two decimals).
3. A `Flaky:` line lists the flaky case ids when there are any, and is absent otherwise.
4. Pipe characters and newlines inside a table cell are escaped or replaced so the table stays valid.
5. `render_comparison_markdown` shows a heading `# <baseline> vs <candidate>`, both rates with one decimal, the words `significant change` or `no significant change`, and one section each for Regressions, Fixes (a section is omitted when empty), listing case ids as bullets.
6. `render_html` returns one self-contained HTML document (no external links or scripts) with the same facts as the Markdown table, a `<title>`, and every text value HTML-escaped (a case id of `<b>` appears as `&lt;b&gt;`).
7. None of the functions raises on a run with zero results; the Markdown then says `Cases: 0`.

## Tests
Each criterion has its own test in `tests/test_report.py`, comparing against exact strings where the format is fixed.
