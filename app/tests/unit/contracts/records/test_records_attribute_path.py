"""Unit tests for ``AttributePath``, the update guard on an attribute nested in a map attribute.

A path is built from its segments and is a ``str`` whose value is the dotted name,
so it is a key of the update's ``expected`` mapping like any attribute name; it
never equals or hashes as a plain string, so one mapping holds a dotted top-level
name and the path with the same text as two guards. Its
segments are checked when it is built; ``validate_record_update`` checks the first
segment against the table's key and the reserved prefix like a top-level guard.
"""

import pytest

from contracts.records import AttributePath, KeySchema, RecordTable, SetAttribute, validate_record_update

TABLE = RecordTable(name="t", key=KeySchema(partition="pk", sort="sk"))
KEY = {"pk": "a", "sk": "1"}

pytestmark = pytest.mark.unit


def test_path_keeps_its_segments_and_reads_as_the_dotted_name() -> None:
    path = AttributePath("postmortem_meeting", "vendor_id")

    assert path.segments == ("postmortem_meeting", "vendor_id")
    assert str(path) == "postmortem_meeting.vendor_id"
    assert isinstance(path, str)


def test_path_equals_only_a_path_with_the_same_segments() -> None:
    path = AttributePath("meeting", "vendor_id")

    assert path == AttributePath("meeting", "vendor_id")
    assert hash(path) == hash(AttributePath("meeting", "vendor_id"))
    assert path != "meeting.vendor_id"
    assert path != AttributePath("meeting", "url")


def test_one_mapping_holds_a_dotted_name_and_the_path_with_the_same_text() -> None:
    expected = {"meeting.vendor_id": "L1", AttributePath("meeting", "vendor_id"): "EV1"}

    assert len(expected) == 2
    assert expected["meeting.vendor_id"] == "L1"
    assert expected[AttributePath("meeting", "vendor_id")] == "EV1"


def test_a_dotted_plain_string_is_not_a_path() -> None:
    assert not isinstance("postmortem_meeting.vendor_id", AttributePath)


@pytest.mark.parametrize(
    "segments",
    [("postmortem_meeting",), (), ("postmortem_meeting", ""), ("map.inner", "field"), ("", "field")],
)
def test_path_needs_two_or_more_plain_segments(segments: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="segment"):
        AttributePath(*segments)


def test_path_into_a_reserved_attribute_is_refused() -> None:
    with pytest.raises(ValueError, match="reserved"):
        AttributePath("_rs_meta", "field")


def test_path_guard_passes_update_validation() -> None:
    validate_record_update(TABLE, KEY, [SetAttribute("status", "open")], {AttributePath("meeting", "vendor_id"): "EV1"})


def test_path_guard_into_a_key_attribute_is_refused() -> None:
    with pytest.raises(ValueError, match="key attribute"):
        validate_record_update(TABLE, KEY, [SetAttribute("status", "open")], {AttributePath("pk", "inner"): "x"})
