"""The eval suite (DECISIONS 129): reference tasks on temporary copies, outcome compared with the expected one."""

import json
import subprocess
from pathlib import Path

from spec_forge.eval_run import EvalCase, log_metrics, main, prepare, read_cases, render_table, run_eval


def template(path: Path) -> Path:
    (path / "Docs" / "Tasks").mkdir(parents=True)
    (path / "src.txt").write_text("x\n", encoding="utf-8")
    return path


def spec(path: Path, name: str = "001-a.md") -> Path:
    path.mkdir(parents=True, exist_ok=True)
    file = path / name
    file.write_text("# Task 001\n", encoding="utf-8")
    return file


def result_line(turns: int, cost: float) -> str:
    return json.dumps({"type": "result", "subtype": "success", "num_turns": turns, "total_cost_usd": cost}) + "\n"


def test_metrics_sum_the_result_events_of_every_log_of_the_job(tmp_path: Path) -> None:
    (tmp_path / "run-001.log").write_text('{"type":"assistant"}\n' + result_line(10, 0.18), encoding="utf-8")
    (tmp_path / "review-run-001.log").write_text(result_line(7, 0.12), encoding="utf-8")
    (tmp_path / "run-002.log").write_text(result_line(99, 9.0), encoding="utf-8")
    (tmp_path / "run-001.txt").write_text("not a log", encoding="utf-8")
    assert log_metrics(tmp_path, "001") == (17, 0.30)
    assert log_metrics(tmp_path / "missing", "001") == (0, 0.0)


def test_a_case_runs_on_a_copy_with_its_spec_and_the_template_stays_clean(tmp_path: Path) -> None:
    base = template(tmp_path / "base")
    case = EvalCase("c1", base, spec(tmp_path / "specs"), "001", "green")
    seen: list[tuple[Path, str]] = []

    def run_job(project: Path, job: str) -> str:
        seen.append((project, job))
        assert (project / "src.txt").exists() and (project / "Docs/Tasks/001-a.md").exists()
        assert (project / ".git").exists()  # the copy is a repository: the task branch needs one
        assert (project / ".spec-forge" / "inbox" / "001.run").exists()
        return "green"

    results = run_eval([case], tmp_path / "work", run_job)
    assert [r.outcome for r in results] == ["green"] and results[0].ok
    assert seen[0][0] == tmp_path / "work" / "c1"
    assert not (base / "Docs/Tasks/001-a.md").exists() and not (base / ".git").exists()


def test_a_wrong_outcome_or_a_crash_is_a_failed_case_and_the_others_still_run(tmp_path: Path) -> None:
    base = template(tmp_path / "base")
    s = spec(tmp_path / "specs")
    cases = [
        EvalCase("a", base, s, "001", "red"),
        EvalCase("b", base, s, "001", "green"),
        EvalCase("c", base, s, "001", "green"),
    ]

    def run_job(project: Path, job: str) -> str:
        if project.name == "b":
            raise RuntimeError("boom")
        return "green"

    results = run_eval(cases, tmp_path / "work", run_job)
    assert [(r.id, r.outcome, r.ok) for r in results] == [
        ("a", "green", False),
        ("b", "error", False),
        ("c", "green", True),
    ]


def test_the_table_and_the_cases_file(tmp_path: Path) -> None:
    base = template(tmp_path / "projects" / "base")
    spec(tmp_path / "specs")
    (tmp_path / "cases.json").write_text(
        json.dumps(
            {
                "cases": [
                    {"id": "s", "project": "projects/base", "spec": "specs/001-a.md", "job": "001", "expect": "green"}
                ]
            }
        ),
        encoding="utf-8",
    )
    cases = read_cases(tmp_path / "cases.json")
    assert cases == [EvalCase("s", base, tmp_path / "specs" / "001-a.md", "001", "green")]
    table = render_table(run_eval(cases, tmp_path / "work", lambda project, job: "red"))
    assert "| s | green | red | FAIL |" in table and "1 of 1 cases differ" in table


def test_main_exits_1_when_a_case_differs_and_writes_json(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    template(tmp_path / "projects" / "base")
    spec(tmp_path / "specs")
    cases = tmp_path / "cases.json"
    cases.write_text(
        json.dumps(
            {
                "cases": [
                    {"id": "s", "project": "projects/base", "spec": "specs/001-a.md", "job": "001", "expect": "red"}
                ]
            }
        ),
        encoding="utf-8",
    )
    code = main(["--cases", str(cases), "--work", str(tmp_path / "work")], run_job=lambda p, j: "green")
    assert code == 1
    data = json.loads((tmp_path / "work" / "eval-results.json").read_text(encoding="utf-8"))
    assert data[0]["id"] == "s" and data[0]["ok"] is False
    assert main(["--cases", str(tmp_path / "none.json"), "--work", str(tmp_path / "w2")]) == 2
    assert subprocess.run(["git", "--version"], capture_output=True).returncode == 0


def test_the_shipped_example_cases_load_and_point_at_real_files() -> None:
    cases_file = Path(__file__).resolve().parents[2] / "examples" / "notes-qa-demo" / "cases.json"
    cases = read_cases(cases_file)
    assert [(c.id, c.expect) for c in cases] == [
        ("search-green", "green"),
        ("contradiction-red", "red"),
        ("cli-verified", "green"),
    ]
    for case in cases:
        assert case.spec.is_file()
        assert (case.project / "spec-forge.json").is_file()


def test_prepare_can_name_the_first_commit(tmp_path: Path) -> None:
    base = template(tmp_path / "base")
    case = EvalCase("c1", base, spec(tmp_path / "specs"), "001", "green")
    project = prepare(case, tmp_path / "work", message="Initial commit")
    log = subprocess.run(["git", "-C", str(project), "log", "--format=%s"], capture_output=True, text=True, check=True)
    assert log.stdout.split() == ["Initial", "commit"]
