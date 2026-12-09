"""RevisionMatch: which stored revisions an If-Match condition names, from the tags the API issued.

Pure-function tests, no stubs. The ETag value of an instance is its revision in canonical decimal;
a tag the API never issued (another form of number, text, a negative) names no revision, so a
condition of only such tags matches none, while "*" matches any revision.
"""

import pytest

from capabilities.webhooks.domain.admin import RevisionMatch, revision_tag

pytestmark = pytest.mark.unit


def test_the_etag_value_of_a_revision_is_its_decimal() -> None:
    assert revision_tag(7) == "7"


def test_the_named_revisions_match_and_others_do_not() -> None:
    match = RevisionMatch.from_tags(frozenset({"3", "7"}))

    assert match == RevisionMatch(revisions=frozenset({3, 7}))
    assert match.matches(7)
    assert not match.matches(4)
    assert match.names_revision


@pytest.mark.parametrize("tag", ["07", "+7", "-1", "7.0", "seven", "", " 7", "٧"])
def test_a_tag_the_api_never_issued_names_no_revision(tag: str) -> None:
    match = RevisionMatch.from_tags(frozenset({tag}))

    assert match == RevisionMatch(revisions=frozenset())
    assert not match.matches(7)
    assert match.names_revision


def test_an_oversized_decimal_tag_names_no_revision_instead_of_raising() -> None:
    """A canonical decimal longer than any issued revision is untrusted input: discarded, never converted."""
    oversized = "9" * 5000

    match = RevisionMatch.from_tags(frozenset({oversized, "7"}))

    assert match == RevisionMatch(revisions=frozenset({7}))


def test_the_longest_issued_revision_still_names_itself() -> None:
    largest = 2**63 - 1

    assert RevisionMatch.from_tags(frozenset({revision_tag(largest)})).matches(largest)


def test_any_matches_every_revision_and_names_none() -> None:
    match = RevisionMatch.from_tags(frozenset(), any_revision=True)

    assert match.matches(0)
    assert match.matches(41)
    assert not match.names_revision


def test_zero_is_the_tag_of_a_record_that_was_never_written_by_a_revision_writer() -> None:
    """An absent revision reads as 0, so "0" is a tag the API issues."""
    assert RevisionMatch.from_tags(frozenset({"0"})).matches(0)
