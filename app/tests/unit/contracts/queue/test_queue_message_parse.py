"""The queue message envelope: building, encoding and strict parsing.

The envelope is a control-plane signal shaped on CloudEvents 1.0 attribute names. These tests
build messages directly and parse JSON texts written by hand, so each case shows the wire
shape a consumer accepts or refuses without any queue involved.
"""

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from contracts.queue import MessageParseError, QueueMessage, encode_message, parse_message

_TYPE = "incident.declare.later_part.v1"
_TIME = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)


def _message(**overrides: object) -> QueueMessage:
    fields: dict[str, object] = {
        "id": "declare_later_part:inc-42",
        "source": "incident.response",
        "type": _TYPE,
        "subject": "incident:inc-42",
        "time": _TIME,
        "correlation_id": "req-1",
    }
    fields.update(overrides)
    return QueueMessage(**fields)  # type: ignore[arg-type]


def _wire(**overrides: object) -> dict[str, object]:
    wire: dict[str, object] = json.loads(encode_message(_message()))
    wire.update(overrides)
    return {key: value for key, value in wire.items() if value is not None}


def test_encode_then_parse_returns_an_equal_message():
    message = _message()

    assert parse_message(encode_message(message), known_types={_TYPE}) == message


def test_encoded_message_carries_cloudevents_attribute_names():
    wire = json.loads(encode_message(_message()))

    assert wire == {
        "specversion": "1.0",
        "id": "declare_later_part:inc-42",
        "source": "incident.response",
        "type": _TYPE,
        "subject": "incident:inc-42",
        "time": "2026-12-17T18:00:00Z",
        "correlationid": "req-1",
    }


def test_message_without_correlation_id_round_trips():
    message = _message(correlation_id=None)

    assert "correlationid" not in json.loads(encode_message(message))
    assert parse_message(encode_message(message), known_types={_TYPE}) == message


def test_parse_without_known_types_accepts_any_well_formed_type():
    message = _message(type="other.thing.v2")

    assert parse_message(encode_message(message)) == message


def test_time_in_another_offset_is_normalised_to_utc():
    eastern = _TIME.astimezone(timezone(timedelta(hours=-5)))

    assert _message(time=eastern).time == _TIME
    assert _message(time=eastern).time.tzinfo is UTC


def test_parse_rejects_an_unknown_type():
    with pytest.raises(MessageParseError, match="unknown type"):
        parse_message(encode_message(_message()), known_types={"other.thing.v1"})


@pytest.mark.parametrize("missing", ["specversion", "id", "source", "type", "subject", "time"])
def test_parse_rejects_a_missing_attribute(missing: str):
    wire = _wire()
    del wire[missing]

    with pytest.raises(MessageParseError):
        parse_message(json.dumps(wire), known_types={_TYPE})


@pytest.mark.parametrize("extra", ["data", "payload", "email"])
def test_parse_rejects_an_extra_payload_field(extra: str):
    with pytest.raises(MessageParseError, match="unexpected"):
        parse_message(json.dumps(_wire(**{extra: {"title": "x"}})), known_types={_TYPE})


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        json.dumps({"specversion": "0.3"}),
    ],
)
def test_parse_rejects_a_body_that_is_not_an_envelope(body: str):
    with pytest.raises(MessageParseError):
        parse_message(body, known_types={_TYPE})


@pytest.mark.parametrize(
    "overrides",
    [
        {"specversion": "0.3"},
        {"id": 42},
        {"time": "2026-12-17T18:00:00"},
        {"time": "yesterday"},
        {"subject": "inc-42"},
        {"type": "Incident.Declare"},
    ],
)
def test_parse_rejects_a_malformed_attribute(overrides: dict[str, object]):
    with pytest.raises(MessageParseError):
        parse_message(json.dumps(_wire(**overrides)), known_types=None)


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": ""},
        {"id": "has space"},
        {"source": "Incident Response"},
        {"type": "incident.declare"},
        {"type": "incident.v1"},
        {"subject": "incident:"},
        {"time": datetime(2026, 12, 17, 18, 0)},
    ],
)
def test_message_refuses_a_malformed_attribute(overrides: dict[str, object]):
    with pytest.raises(ValueError):
        _message(**overrides)
