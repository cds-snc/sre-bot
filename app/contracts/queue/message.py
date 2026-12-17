"""The queue message envelope: a control-plane signal shaped on CloudEvents 1.0 attribute names.

A message names what happened and to which entity; it carries no entity data and no secrets,
so a consumer re-fetches the entity before acting (decisions/reliability.md, Queuing). On the
wire it is a CloudEvents structured-mode JSON object with no ``data``; an incompatible change
is a new ``type``, versioned by its last segment.
"""

import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

SPEC_VERSION = "1.0"

_ID = re.compile(r"^\S{1,512}$")
_SOURCE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
TYPE_PATTERN = re.compile(r"^[a-z_]+(\.[a-z_]+)+\.v[0-9]+$")
_SUBJECT = re.compile(r"^[a-z_]+:\S+$")

# CloudEvents extension names are lowercase letters and digits only, so the
# correlation id travels as ``correlationid``.
_CORRELATION = "correlationid"
_REQUIRED = frozenset({"specversion", "id", "source", "type", "subject", "time"})
_ALLOWED = _REQUIRED | {_CORRELATION}


class MessageParseError(ValueError):
    """A queue body is not a valid envelope, or its type is not one this consumer knows."""


@dataclass(frozen=True, slots=True)
class QueueMessage:
    """One queue message.

    Attributes:
        id: The producer's deterministic id ``<intent>:<subject id>``, stable across
            redeliveries; consumers deduplicate on it, never on the queue's message id.
        source: The owning feature, as a dotted lowercase name (``incident.response``).
        type: What happened, versioned: ``<feature>.<event>.v<N>``.
        subject: The entity it is about: ``<entity kind>:<id>``.
        time: When the producer recorded it; normalised to UTC.
        correlation_id: The request or job that caused it, for log correlation.

    Raises:
        ValueError: An attribute does not match its pattern, or ``time`` is naive.
    """

    id: str
    source: str
    type: str
    subject: str
    time: datetime
    correlation_id: str | None = None

    def __post_init__(self) -> None:
        _check(_ID, self.id, "id")
        _check(_SOURCE, self.source, "source")
        _check(TYPE_PATTERN, self.type, "type")
        _check(_SUBJECT, self.subject, "subject")
        if self.time.tzinfo is None:
            raise ValueError("time must carry a time zone")
        object.__setattr__(self, "time", self.time.astimezone(UTC))
        if self.correlation_id is not None:
            _check(_ID, self.correlation_id, "correlation_id")


def encode_message(message: QueueMessage) -> str:
    """The message as its CloudEvents structured-mode JSON text."""
    wire: dict[str, str] = {
        "specversion": SPEC_VERSION,
        "id": message.id,
        "source": message.source,
        "type": message.type,
        "subject": message.subject,
        "time": message.time.isoformat().replace("+00:00", "Z"),
    }
    if message.correlation_id is not None:
        wire[_CORRELATION] = message.correlation_id
    return json.dumps(wire, separators=(",", ":"))


def parse_message(body: str, *, known_types: Collection[str] | None = None) -> QueueMessage:
    """Parse a queue body strictly.

    Args:
        body: The JSON text received from the queue.
        known_types: The types this consumer handles; None accepts any well-formed type
            (the outbox relay re-reads its own entries without knowing the handlers).

    Raises:
        MessageParseError: The body is not JSON, misses or adds an attribute, holds a
            malformed value, or names a type outside ``known_types``.
    """
    try:
        wire: Any = json.loads(body)
    except ValueError as exc:
        raise MessageParseError("body is not JSON") from exc
    if not isinstance(wire, dict):
        raise MessageParseError("body is not a JSON object")
    missing = _REQUIRED - wire.keys()
    if missing:
        raise MessageParseError(f"missing attributes: {sorted(missing)}")
    unexpected = wire.keys() - _ALLOWED
    if unexpected:
        raise MessageParseError(f"unexpected attributes: {sorted(unexpected)}")
    if not all(isinstance(value, str) for value in wire.values()):
        raise MessageParseError("every attribute is a string")
    if wire["specversion"] != SPEC_VERSION:
        raise MessageParseError(f"specversion {wire['specversion']!r} is not {SPEC_VERSION}")
    if known_types is not None and wire["type"] not in known_types:
        raise MessageParseError(f"unknown type {wire['type']!r}")
    try:
        time = datetime.fromisoformat(wire["time"])
        return QueueMessage(
            id=wire["id"],
            source=wire["source"],
            type=wire["type"],
            subject=wire["subject"],
            time=time,
            correlation_id=wire.get(_CORRELATION),
        )
    except ValueError as exc:
        raise MessageParseError(str(exc)) from exc


def _check(pattern: re.Pattern[str], value: object, name: str) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"{name} {value!r} does not match {pattern.pattern}")
