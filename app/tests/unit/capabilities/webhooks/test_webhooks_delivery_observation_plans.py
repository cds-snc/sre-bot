"""Unit tests for the delivery observation plan: which facts a delivery adds to an instance record.

The plan is pure, so each test hands it a stored item and what the delivery showed, and asserts
the guarded changes it returns, or that it returns none when nothing is new.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from capabilities.webhooks.domain.observation import (
    TOPIC_ARNS,
    TOPIC_REVISION,
    DeliverySeen,
    DeliveryShape,
    MediaClass,
    checked_topic_arn,
    fact_attribute,
    media_class,
    plan_observation,
)
from contracts.records import IncrementAttribute, SetAttribute

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
TOPIC = "arn:aws:sns:ca-central-1:123456789012:sre-alerts"
OTHER_TOPIC = "arn:aws:sns:ca-central-1:123456789012:budget-alerts"


def _item(**attributes: Any) -> dict[str, Any]:
    return {"id": "token-1", "channel": "C-1", "active": True, **attributes}


def _changes(plan: Any) -> dict[str, Any]:
    return {change.attribute: change for change in plan.changes}


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("application/json", MediaClass.JSON),
        ("Application/JSON; charset=UTF-8", MediaClass.JSON),
        (" text/plain ;charset=utf-8", MediaClass.TEXT),
        ("application/x-www-form-urlencoded", MediaClass.FORM),
        (None, MediaClass.ABSENT),
        ("", MediaClass.ABSENT),
        ("application/xml", MediaClass.OTHER),
        ("text/plain\r\nX-Injected: 1", MediaClass.OTHER),
        ("x" * 100_000, MediaClass.OTHER),
    ],
)
def test_a_content_type_maps_onto_the_allowlist_and_never_keeps_the_raw_header(header: str | None, expected: MediaClass) -> None:
    assert media_class(header) is expected


@pytest.mark.parametrize(
    "value",
    [
        "arn:aws:sns:ca-central-1:123456789012",
        "arn:aws:sqs:ca-central-1:123456789012:queue",
        "arn:aws:sns:ca-central-1:12345:topic",
        "arn:aws:sns::123456789012:topic",
        "arn:aws:sns:ca-central-1:123456789012:bad name",
        "arn:aws:sns:ca-central-1:123456789012:" + "t" * 400,
        "https://example.com/arn:aws:sns",
        None,
        42,
    ],
)
def test_a_malformed_or_oversized_topic_arn_is_not_kept(value: object) -> None:
    assert checked_topic_arn(value, max_chars=320) is None


@pytest.mark.parametrize("value", [TOPIC, "arn:aws:sns:ca-central-1:123456789012:alerts.fifo"])
def test_a_well_formed_topic_arn_is_kept(value: str) -> None:
    assert checked_topic_arn(value, max_chars=320) == value


def test_the_first_sight_of_a_fact_sets_its_first_seen_time_guarded_on_its_absence() -> None:
    seen = DeliverySeen(DeliveryShape.SLACK_JSON, MediaClass.JSON)

    plan = plan_observation(_item(), seen, now=NOW, max_topics=10)

    assert plan is not None
    attribute = fact_attribute(DeliveryShape.SLACK_JSON, MediaClass.JSON)
    assert attribute == "observed_slack_json_json"
    assert plan.changes == (SetAttribute(attribute, NOW.isoformat()),)
    assert plan.expected == {attribute: None}
    assert (plan.new_fact, plan.topic_added) == (attribute, False)


def test_a_fact_already_on_the_record_plans_nothing() -> None:
    attribute = fact_attribute(DeliveryShape.TEXT, MediaClass.ABSENT)
    item = _item(**{attribute: "2026-12-01T00:00:00+00:00"})

    assert plan_observation(item, DeliverySeen(DeliveryShape.TEXT, MediaClass.ABSENT), now=NOW, max_topics=10) is None


def test_a_record_without_instance_ref_or_protocol_is_observed() -> None:
    plan = plan_observation({"id": "token-1"}, DeliverySeen(DeliveryShape.TEXT, MediaClass.TEXT), now=NOW, max_topics=10)

    assert plan is not None
    assert plan.new_fact == "observed_text_text"


def test_a_second_shape_on_the_same_record_is_its_own_fact() -> None:
    first = fact_attribute(DeliveryShape.AWS_SNS, MediaClass.TEXT)
    item = _item(**{first: "2026-12-01T00:00:00+00:00"})

    plan = plan_observation(item, DeliverySeen(DeliveryShape.SLACK_JSON, MediaClass.JSON), now=NOW, max_topics=10)

    assert plan is not None
    assert set(_changes(plan)) == {"observed_slack_json_json"}


def test_a_new_topic_is_appended_under_the_topic_revision_it_read() -> None:
    fact = fact_attribute(DeliveryShape.AWS_SNS, MediaClass.TEXT)
    item = _item(**{fact: "2026-12-01T00:00:00+00:00", TOPIC_ARNS: [TOPIC], TOPIC_REVISION: 1})

    plan = plan_observation(item, DeliverySeen(DeliveryShape.AWS_SNS, MediaClass.TEXT, OTHER_TOPIC), now=NOW, max_topics=10)

    assert plan is not None
    changes = _changes(plan)
    assert changes[TOPIC_ARNS] == SetAttribute(TOPIC_ARNS, [TOPIC, OTHER_TOPIC])
    assert changes[TOPIC_REVISION] == IncrementAttribute(TOPIC_REVISION, 1)
    assert plan.expected == {TOPIC_REVISION: 1}
    assert (plan.new_fact, plan.topic_added) == (None, True)


def test_the_first_topic_and_its_fact_are_written_together_guarded_on_both_absences() -> None:
    plan = plan_observation(_item(), DeliverySeen(DeliveryShape.AWS_SNS, MediaClass.JSON, TOPIC), now=NOW, max_topics=10)

    assert plan is not None
    fact = fact_attribute(DeliveryShape.AWS_SNS, MediaClass.JSON)
    assert set(_changes(plan)) == {fact, TOPIC_ARNS, TOPIC_REVISION}
    assert plan.expected == {fact: None, TOPIC_REVISION: None}


def test_a_stored_revision_read_as_a_decimal_is_guarded_as_an_integer() -> None:
    item = _item(**{TOPIC_ARNS: [TOPIC], TOPIC_REVISION: Decimal(3)})

    plan = plan_observation(item, DeliverySeen(DeliveryShape.AWS_SNS, MediaClass.TEXT, OTHER_TOPIC), now=NOW, max_topics=10)

    assert plan is not None
    assert plan.expected[TOPIC_REVISION] == 3
    assert type(plan.expected[TOPIC_REVISION]) is int


def test_a_known_topic_plans_nothing_and_a_full_list_drops_a_new_one() -> None:
    fact = fact_attribute(DeliveryShape.AWS_SNS, MediaClass.TEXT)
    known = _item(**{fact: "2026-12-01T00:00:00+00:00", TOPIC_ARNS: [TOPIC], TOPIC_REVISION: 1})

    assert plan_observation(known, DeliverySeen(DeliveryShape.AWS_SNS, MediaClass.TEXT, TOPIC), now=NOW, max_topics=10) is None
    assert (
        plan_observation(known, DeliverySeen(DeliveryShape.AWS_SNS, MediaClass.TEXT, OTHER_TOPIC), now=NOW, max_topics=1) is None
    )


def test_an_unreadable_stored_topic_list_is_left_untouched() -> None:
    fact = fact_attribute(DeliveryShape.AWS_SNS, MediaClass.TEXT)
    item = _item(**{fact: "2026-12-01T00:00:00+00:00", TOPIC_ARNS: "not a list", TOPIC_REVISION: 1})

    assert plan_observation(item, DeliverySeen(DeliveryShape.AWS_SNS, MediaClass.TEXT, TOPIC), now=NOW, max_topics=10) is None


def test_a_topic_on_a_non_sns_shape_is_ignored() -> None:
    plan = plan_observation(_item(), DeliverySeen(DeliveryShape.SLACK_JSON, MediaClass.JSON, TOPIC), now=NOW, max_topics=10)

    assert plan is not None
    assert TOPIC_ARNS not in _changes(plan)
