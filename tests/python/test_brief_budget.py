"""Brief slice 1: turn budget per profile, model and spec header (DECISIONS 031)."""

from spec_forge.brief import job_max_turns, max_turns, spec_profile, spec_turns


def test_each_profile_has_its_budget() -> None:
    assert max_turns("quick", "opus") == 45
    assert max_turns("standard", "opus") == 70
    assert max_turns("long", "opus") == 90
    assert max_turns("full", "opus") == 120


def test_an_unknown_profile_gets_the_quick_budget() -> None:
    assert max_turns("nonsense", "opus") == 45


def test_haiku_gets_sixty_percent_rounded_down() -> None:
    assert max_turns("quick", "haiku") == 27
    assert max_turns("full", "haiku") == 72


def test_a_spec_turns_value_overrides_the_profile_in_range_only() -> None:
    assert max_turns("quick", "opus", spec_turns=30) == 30
    assert max_turns("quick", "opus", spec_turns=10) == 45


def test_turns_are_read_from_the_header_only() -> None:
    assert spec_turns("# t\nTurns: 60\n") == 60
    assert spec_turns("# t\nturns: 60\n") == 60
    assert spec_turns("# t\nTurns: 5\n") == 0
    header = "\n".join(["# t", "a", "b", "c", "d", "e", "Turns: 60"])
    assert spec_turns(header) == 0


def test_profile_is_read_from_the_header_and_defaults_to_quick() -> None:
    assert spec_profile("# t\nProfile: long\n") == "long"
    assert spec_profile("# t\nProfile: weird\n") == "quick"
    assert spec_profile("# t\n") == "quick"


def test_a_job_without_a_spec_gets_the_quick_budget() -> None:
    assert job_max_turns("", "opus") == 45
    assert job_max_turns("# t\nProfile: long\nTurns: 100\n", "opus") == 100
