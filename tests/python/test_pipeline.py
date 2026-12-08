"""The job pipeline (DECISIONS 107): builder, commit, review, verifier, one outcome for the loop."""

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from spec_forge.file_blocks import FileMarkers
from spec_forge.pipeline import Pipeline, PipelineConfig, outcome_word
from spec_forge.review import ReviewSettings
from spec_forge.review_run import RunAgent
from spec_forge.test_author import AuthorSettings
from spec_forge.verifier import VerifierSettings

MARKERS = FileMarkers(open="<<<FILE {path}>>>", end="<<<END>>>")
SPEC = "# Task 001\n\n## Scope\nsrc/dmg.py\n\n## Acceptance criteria\n1. damage is reduced by armor\n"


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


def project(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "Docs/Tasks").mkdir(parents=True)
    (tmp_path / "Docs/Reports").mkdir(parents=True)
    (tmp_path / "Docs/Tasks/001-damage.md").write_text(SPEC)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/dmg.py").write_text("def hit(x):\n    return x\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    (tmp_path / "Docs/Reports/jobbase-001.txt").write_text(git(tmp_path, "rev-parse", "HEAD") + "\n")
    return tmp_path


def builder(root: Path, status: str = "GREEN", code: int = 0, header: str = "Status") -> Callable[[str], int]:
    def build(job: str) -> int:
        (root / "src/dmg.py").write_text("def hit(x, armor=0):\n    return x - armor\n")
        (root / f"Docs/Reports/{job}.md").write_text(
            f"# Report {job}\n{header}: {status}\n\n| 1 | damage is reduced by armor | done |\n\nStats: 1 turn\n"
        )
        return code

    return build


def agents(review: str, verify: str, calls: list[str]) -> RunAgent:
    def run(argv: Sequence[str], log: Path) -> int:
        kind = "review" if "reviewer" in " ".join(argv) else "verifier"
        calls.append(kind)
        reply = review if kind == "review" else verify
        log.write_text(json.dumps({"type": "result", "result": reply}) + "\n", encoding="utf-8")
        return 0

    return run


def config(root: Path, run_agent: RunAgent, *, verifier: bool = True, five: int | None = 10) -> PipelineConfig:
    def commit(job: str) -> None:
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", f"job {job}")

    return PipelineConfig(
        root=root,
        review=ReviewSettings(enabled=True, model="sonnet"),
        author=AuthorSettings(),
        verifier=VerifierSettings(enabled=verifier, command="run-it", report="Docs/Reports/verify-{id}.md"),
        markers=MARKERS,
        run_agent=run_agent,
        five=lambda: five,
        verify=lambda job: "BUILD: PASS\n",
        commit=commit,
    )


PROOF = "<<<FILE Docs/Reports/verify-001.md>>>\n- C1 (visible): Proof: visual\n<<<END>>>\n"


def test_a_green_job_passes_review_and_verifier(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[str] = []
    pipe = Pipeline(builder(root), config(root, agents("Review: PASS\n", PROOF, calls)))
    assert pipe.start("001") == 0
    assert pipe.outcome("001") == "green" and calls == ["review", "verifier"]
    report = (root / "Docs/Reports/001.md").read_text()
    assert "Verdict: GREEN" in report and "## Review" in report and "## Verifier" in report


def test_a_failed_review_stops_the_pipeline_with_red(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[str] = []
    pipe = Pipeline(builder(root), config(root, agents("Review: FAIL\n- armor ignored\n", PROOF, calls)))
    pipe.start("001")
    assert pipe.outcome("001") == "red" and calls == ["review"]


def test_a_verifier_without_proof_turns_green_red(tmp_path: Path) -> None:
    root = project(tmp_path)
    bad = "<<<FILE Docs/Reports/verify-001.md>>>\n- C1 (visible): Proof: not checked\n<<<END>>>\n"
    pipe = Pipeline(builder(root), config(root, agents("Review: PASS\n", bad, [])))
    pipe.start("001")
    assert pipe.outcome("001") == "red"


def test_a_red_builder_skips_review_and_keeps_its_exit_code(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[str] = []
    pipe = Pipeline(builder(root, "RED", code=1), config(root, agents("Review: PASS\n", PROOF, calls)))
    assert pipe.start("001") == 1
    assert pipe.outcome("001") == "red" and "review" not in calls


def test_a_report_with_a_verdict_line_works_too(tmp_path: Path) -> None:
    root = project(tmp_path)
    pipe = Pipeline(builder(root, header="Verdict"), config(root, agents("Review: PASS\n", PROOF, []), verifier=False))
    pipe.start("001")
    assert pipe.outcome("001") == "green"


def test_no_report_means_missing_and_nothing_runs(tmp_path: Path) -> None:
    root = project(tmp_path)
    calls: list[str] = []
    pipe = Pipeline(lambda job: 0, config(root, agents("Review: PASS\n", PROOF, calls)))
    pipe.start("001")
    assert pipe.outcome("001") == "missing" and calls == []


def test_outcome_words() -> None:
    assert [outcome_word(v) for v in ("GREEN", "NEEDS-EYES", "RED", "REVIEW-FAIL", "NEEDS-ATTENTION", "")] == [
        "green",
        "needs-eyes",
        "red",
        "red",
        "red",
        "unknown",
    ]


def test_a_stopped_test_author_skips_the_builder(tmp_path: Path) -> None:
    root = project(tmp_path)
    built: list[str] = []

    def build(job: str) -> int:
        built.append(job)
        return 0

    base = config(root, agents("Review: PASS\n", PROOF, []))
    author = AuthorSettings(enabled=True, write_globs=("Tests/{id}-*.json",), markers=MARKERS)
    cfg = PipelineConfig(**{**base.__dict__, "author": author})
    pipe = Pipeline(build, cfg)
    assert pipe.start("001") == 1
    assert built == [] and pipe.outcome("001") == "red" and pipe.notes["001"].startswith("test author failed:")


def test_the_report_carries_the_time_of_every_stage(tmp_path: Path) -> None:
    root = project(tmp_path)
    ticks = iter(range(0, 1000, 10))
    pipe = Pipeline(builder(root), config(root, agents("Review: PASS\n", PROOF, [])), clock=lambda: float(next(ticks)))
    pipe.start("001")
    report = (root / "Docs/Reports/001.md").read_text()
    assert "Timing: build 10s, verify 10s, review 10s, verifier 10s" in report
    assert report.count("Timing:") == 1
    assert "## Review" in report and "## Verifier" in report


def test_a_report_without_stats_gets_a_stats_line_with_the_times(tmp_path: Path) -> None:
    from spec_forge.pipeline import write_timing

    report = tmp_path / "001.md"
    report.write_text("# Report\nVerdict: GREEN\n\nbody\n", encoding="utf-8")
    write_timing(report, {"build": 61.4})
    text = report.read_text(encoding="utf-8")
    assert text.splitlines()[2] == "Timing: build 61s" and text.rstrip().endswith("Stats: build 61s")
