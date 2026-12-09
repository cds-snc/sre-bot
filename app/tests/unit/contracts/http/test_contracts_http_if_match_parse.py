"""IfMatch reads an If-Match header as RFC 9110 13.1.1 evaluates it, and strong_etag writes one entity tag.

Pure-function tests over header strings, no stubs. They assert that an absent header is no
condition, that "*" matches any current representation, that a list matches through any of its
strong tags (a comma inside quotes stays in its tag), and that a weak or malformed tag never
matches, since If-Match compares strongly: such a header is a condition that is false, not a
request without one.
"""

import pytest

from contracts.http import IfMatch, strong_etag

pytestmark = pytest.mark.unit


def test_an_absent_header_is_no_condition() -> None:
    assert IfMatch.parse(None) is None


@pytest.mark.parametrize("header", ["*", " * "])
def test_a_star_matches_any_current_representation(header: str) -> None:
    condition = IfMatch.parse(header)

    assert condition == IfMatch(tags=frozenset(), any=True)
    assert condition.matches("7")


def test_a_list_matches_through_any_of_its_strong_tags() -> None:
    condition = IfMatch.parse('"3", "7" ,"9"')

    assert condition == IfMatch(tags=frozenset({"3", "7", "9"}))
    assert condition.matches("7")
    assert not condition.matches("4")


def test_a_comma_inside_quotes_stays_in_its_tag() -> None:
    assert IfMatch.parse('"a,b"') == IfMatch(tags=frozenset({"a,b"}))


def test_empty_list_elements_are_skipped() -> None:
    assert IfMatch.parse(', "3",,') == IfMatch(tags=frozenset({"3"}))


@pytest.mark.parametrize("header", ['W/"7"', 'W/"7", W/"8"'])
def test_a_weak_tag_never_matches(header: str) -> None:
    condition = IfMatch.parse(header)

    assert condition == IfMatch(tags=frozenset())
    assert condition is not None and not condition.matches("7")


@pytest.mark.parametrize("header", ["7", "", '"7', '"7" junk', '*, "7"', '"7"x'])
def test_a_malformed_header_matches_nothing(header: str) -> None:
    condition = IfMatch.parse(header)

    assert condition is not None
    assert not condition.any
    assert not condition.matches("7")


@pytest.mark.parametrize("header", ['"\x01"', '"a b"', '"\t7"', '"7\x7f"', '"caf\u00e9\u2603"'])
def test_a_tag_outside_the_etagc_characters_matches_nothing(header: str) -> None:
    """RFC 9110 etagc is "!", "#" to "~" and obs-text: a control, space, DEL or non-Latin-1 character is malformed."""
    condition = IfMatch.parse(header)

    assert condition == IfMatch(tags=frozenset())


def test_obs_text_is_read_as_part_of_a_tag() -> None:
    """obs-text (0x80 to 0xFF, as a Latin-1 decoded header carries it) is allowed in an entity tag."""
    assert IfMatch.parse('"caf\u00e9"') == IfMatch(tags=frozenset({"caf\u00e9"}))


def test_a_malformed_element_keeps_no_tag_after_it_but_the_ones_before() -> None:
    """Parsing stops at the first element it cannot read; the strong tags read before it still match."""
    assert IfMatch.parse('"3", bare, "7"') == IfMatch(tags=frozenset({"3"}))


def test_strong_etag_quotes_an_opaque_value_that_parses_back() -> None:
    etag = strong_etag("7")

    assert etag == '"7"'
    assert IfMatch.parse(etag) == IfMatch(tags=frozenset({"7"}))


@pytest.mark.parametrize("value", ['a"b', "a b", "tab\tin", "café"])
def test_strong_etag_refuses_a_value_that_cannot_be_an_entity_tag(value: str) -> None:
    with pytest.raises(ValueError, match="entity tag"):
        strong_etag(value)


@pytest.mark.parametrize(
    ("header", "tags"),
    [
        ("\t" * 20_000 + '"7"', {"7"}),
        ('"7"' + "\t" * 20_000, {"7"}),
        ('"7"' + "\t" * 20_000 + "x", set()),
        ("\t" * 20_000 + "x", set()),
        (", \t" * 10_000 + '"7"', {"7"}),
        ('W/"7"' + " " * 20_000 + ', "8"', {"8"}),
    ],
    ids=["leading", "trailing", "trailing-junk", "only-junk", "empty-elements", "weak-then-strong"],
)
def test_long_whitespace_runs_read_as_short_ones(header: str, tags: set[str]) -> None:
    """Whitespace runs of any length are read once: the parser scans by hand, with no backtracking pattern."""
    assert IfMatch.parse(header) == IfMatch(tags=frozenset(tags))
