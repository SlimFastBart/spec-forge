"""Watcher slice 2: which lane takes a job file, and the order the watcher picks them (DECISIONS 024)."""

from spec_forge.jobs import lane_of, queue_run_order, run_order


def test_numbered_batch_merge_and_scenario_jobs_belong_to_the_builder_lane() -> None:
    for name in ["012", "batch", "merge-012", "scenario-x1"]:
        assert lane_of(name) == "builder", name


def test_analyses_approvals_queue_and_cancel_belong_to_the_drafts_lane() -> None:
    for name in ["analyze-g23", "approve-g23", "queue-g23", "cancel-g23"]:
        assert lane_of(name) == "drafts", name


def test_other_names_belong_to_no_lane() -> None:
    assert lane_of("notes") is None
    assert lane_of("1234") is None


def test_queue_order_comes_first_then_the_rest_lowest_number_first() -> None:
    assert queue_run_order(["001", "002", "005"], ["005", "002"]) == ["005", "002", "001"]


def test_queue_order_ignores_numbers_that_are_not_todo() -> None:
    assert queue_run_order(["001"], ["009"]) == ["001"]


def test_numbered_jobs_run_before_batch_and_analyses_go_last() -> None:
    names = ["analyze-g23", "batch", "012", "003"]
    assert run_order(names, {}, []) == ["003", "012", "batch", "analyze-g23"]


def test_analyses_with_a_higher_priority_run_first() -> None:
    names = ["analyze-h10", "001", "analyze-g23"]
    assert run_order(names, {"g23": 0, "h10": 2}, []) == ["001", "analyze-g23", "analyze-h10"]
