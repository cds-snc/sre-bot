"""What a legacy delivery showed, and the guarded update that records what is new on its instance.

The protocol of a legacy instance is learned from its traffic (decisions/webhooks.md section 10).
Each delivery the legacy route answered after classifying it is one fact, its shape and media type,
kept as its own attribute holding the time it was first seen and written only while absent, as the
legacy data upgrade rules guard on absence (decisions/incident-management.md Migration). A verified
SNS topic joins a capped list under a revision guard, the one open set. Every stored value comes from
a closed set or a checked ARN: the raw header and the payload are never kept.
TODO(TASK-37.5): delete with the legacy route.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from contracts.records import ExpectedValue, IncrementAttribute, RecordChange, SetAttribute

TOPIC_ARNS = "observed_topic_arns"
TOPIC_REVISION = "observed_topic_revision"

_PARTITIONS = frozenset({"aws", "aws-cn", "aws-us-gov"})
_REGION_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")
_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
_FIFO = ".fifo"


class DeliveryShape(StrEnum):
    """The shape the legacy route classified a delivery as."""

    AWS_SNS = "aws_sns"
    SLACK_JSON = "slack_json"
    TEXT = "text"
    ACCESS_REQUEST = "access_request"


class MediaClass(StrEnum):
    """The delivery's media type, mapped onto an allowlist: the raw header is never kept."""

    JSON = "json"
    TEXT = "text"
    FORM = "form"
    ABSENT = "absent"
    OTHER = "other"


_MEDIA_TYPES = {
    "application/json": MediaClass.JSON,
    "text/plain": MediaClass.TEXT,
    "application/x-www-form-urlencoded": MediaClass.FORM,
}


@dataclass(frozen=True)
class DeliverySeen:
    """One delivery's observable facts: its shape, its media class and, for SNS, its checked topic."""

    shape: DeliveryShape
    media: MediaClass
    topic_arn: str | None = None


@dataclass(frozen=True)
class Observation:
    """One guarded update recording what is new: ``new_fact`` names the fact attribute it adds, if any."""

    changes: tuple[RecordChange, ...]
    expected: Mapping[str, ExpectedValue]
    new_fact: str | None
    topic_added: bool


def media_class(content_type: str | None) -> MediaClass:
    """Map a Content-Type onto the allowlist: type and subtype, case-folded, parameters dropped (RFC 9110 8.3.1)."""
    if content_type is None or not content_type.strip():
        return MediaClass.ABSENT
    media_type = content_type.split(";", 1)[0].strip().lower()
    return _MEDIA_TYPES.get(media_type, MediaClass.OTHER)


def checked_topic_arn(value: object, max_chars: int) -> str | None:
    """Return ``value`` when it is an SNS topic ARN within ``max_chars``, otherwise None."""
    if not isinstance(value, str) or len(value) > max_chars:
        return None
    parts = value.split(":")
    if len(parts) != 6:
        return None
    prefix, partition, service, region, account, name = parts
    base = name.removesuffix(_FIFO)
    well_formed = (
        prefix == "arn"
        and partition in _PARTITIONS
        and service == "sns"
        and bool(region)
        and set(region) <= _REGION_CHARS
        and len(account) == 12
        and account.isdigit()
        and bool(base)
        and set(base) <= _NAME_CHARS
    )
    return value if well_formed else None


def fact_attribute(shape: DeliveryShape, media: MediaClass) -> str:
    """The attribute holding the first-seen time of a (shape, media) fact."""
    return f"observed_{shape.value}_{media.value}"


def plan_observation(item: Mapping[str, Any], seen: DeliverySeen, *, now: datetime, max_topics: int) -> Observation | None:
    """Return the guarded update recording what ``seen`` adds to ``item``, or None when nothing is new.

    A new fact is set guarded on its absence. A new topic is appended under the topic revision read,
    which the update increments; a full list, or a stored list or revision that cannot be read, leaves
    the topics untouched.
    """
    changes: list[RecordChange] = []
    expected: dict[str, ExpectedValue] = {}
    fact = fact_attribute(seen.shape, seen.media)
    new_fact = None
    if item.get(fact) is None:
        changes.append(SetAttribute(fact, now.isoformat()))
        expected[fact] = None
        new_fact = fact

    topic_added = False
    if seen.shape is DeliveryShape.AWS_SNS and seen.topic_arn is not None:
        stored = item.get(TOPIC_ARNS, [])
        revision = _revision(item.get(TOPIC_REVISION))
        readable = isinstance(stored, list) and all(isinstance(topic, str) for topic in stored) and revision is not False
        if readable and seen.topic_arn not in stored and len(stored) < max_topics:
            changes.append(SetAttribute(TOPIC_ARNS, [*stored, seen.topic_arn]))
            changes.append(IncrementAttribute(TOPIC_REVISION, 1))
            expected[TOPIC_REVISION] = revision
            topic_added = True

    if not changes:
        return None
    return Observation(changes=tuple(changes), expected=expected, new_fact=new_fact, topic_added=topic_added)


def _revision(value: object) -> int | None | bool:
    """The stored topic revision as an int, None when absent, or False when it cannot be read."""
    if value is None:
        return None
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value
    if isinstance(value, Decimal) and value == value.to_integral_value():
        return int(value)
    return False
