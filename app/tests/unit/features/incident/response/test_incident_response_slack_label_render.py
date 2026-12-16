"""``capped_label``: a bot-written label in every language when the joined form fits its cap.

Pure function over strings, no stubs. The rule is decisions/languages.md's: the
labels of each language, in the order given, joined by ``" / "`` when that whole
form fits the platform's cap, else the first language's label alone; a language
whose label reads the same as an earlier one adds nothing.
"""

import pytest

from features.incident.response.entrypoints.slack_labels import SLACK_BUTTON_CAP, capped_label

pytestmark = pytest.mark.unit


def test_a_label_that_fits_carries_every_language_in_order() -> None:
    assert capped_label(("Status", "Statut"), cap=SLACK_BUTTON_CAP) == "Status / Statut"
    assert capped_label(("Statut", "Status"), cap=SLACK_BUTTON_CAP) == "Statut / Status"


def test_a_joined_label_over_the_cap_shows_the_first_language() -> None:
    english = "e" * 40
    french = "f" * 40

    assert capped_label((english, french), cap=SLACK_BUTTON_CAP) == english


def test_the_cap_is_judged_against_the_whole_joined_label() -> None:
    assert capped_label(("a" * 36, "b" * 36), cap=75) == f"{'a' * 36} / {'b' * 36}"
    assert capped_label(("a" * 36, "b" * 37), cap=75) == "a" * 36


def test_a_label_that_reads_the_same_in_two_languages_appears_once() -> None:
    assert capped_label(("Google Meet", "Google Meet"), cap=SLACK_BUTTON_CAP) == "Google Meet"


def test_a_first_label_over_the_cap_is_cut_to_it() -> None:
    assert capped_label(("x" * 80,), cap=SLACK_BUTTON_CAP) == "x" * 75


def test_no_labels_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one"):
        capped_label((), cap=SLACK_BUTTON_CAP)
