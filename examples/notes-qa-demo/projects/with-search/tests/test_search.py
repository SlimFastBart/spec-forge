from notes_qa.notes import Note
from notes_qa.search import search


def test_a_note_matches_when_every_word_is_in_title_or_body_ignoring_case() -> None:
    split = Note("Milk", "ask ANNA")
    only_one_word = Note("Milk", "buy 2 litres")
    assert search([split, only_one_word], "mILK anna") == [split]


def test_results_are_ordered_by_occurrences_with_title_double_and_ties_in_input_order() -> None:
    once = Note("A", "tea")
    in_title = Note("Tea", "none")
    thrice = Note("B", "tea tea tea")
    twice = Note("C", "tea tea")
    assert search([once, in_title, thrice, twice], "tea") == [thrice, in_title, twice, once]


def test_an_empty_or_blank_query_returns_an_empty_list() -> None:
    notes = [Note("A", "x")]
    assert search(notes, "") == []
    assert search(notes, " \t\n") == []


def test_search_does_not_change_the_given_list() -> None:
    notes = [Note("A", "tea"), Note("B", "tea tea"), Note("C", "x")]
    before = list(notes)
    search(notes, "tea")
    assert notes == before
