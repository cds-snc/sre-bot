"""Unit tests for planning one webhook record's upgrade: what is written, what is refused and what is skipped.

The plan is pure: records are plain mappings in the legacy stored shape, the reference factory is
fixed, and assertions are on the planned attribute changes and the equality guard.
"""

from decimal import Decimal
from typing import Any

import pytest

from capabilities.webhooks.domain.instance_upgrade import InstanceUpgrade, UnreadableInstance, plan_instance_upgrade
from capabilities.webhooks.store import instance_from_item
from contracts.records import IncrementAttribute, SetAttribute

pytestmark = pytest.mark.unit

TENANT = "T-SLACK"
FORBIDDEN = {"state", "owner", "protocol", "sender_kinds", "topic_arns", "active", "channel", "hook_type", "id"}


def legacy(**overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "url-token-1",
        "channel": "C-LEGACY",
        "name": "budgets",
        "created_at": "2026-01-02 03:04:05",
        "active": True,
        "user_id": "U-CREATOR",
        "invocation_count": Decimal(3),
        "hook_type": "alert",
    }
    item.update(overrides)
    return {name: value for name, value in item.items() if value is not None}


def planned(item: dict[str, Any]) -> InstanceUpgrade:
    plan = plan_instance_upgrade(item, TENANT, new_ref=lambda: "ref-1")
    assert isinstance(plan, InstanceUpgrade)
    return plan


def written(plan: InstanceUpgrade) -> dict[str, Any]:
    return {change.attribute: change.value for change in plan.changes if isinstance(change, SetAttribute)}


def test_a_legacy_record_gets_its_reference_tier_destination_and_marker() -> None:
    plan = planned(legacy())

    assert written(plan) == {
        "instance_ref": "ref-1",
        "auth_tier": "legacy",
        "destinations": [{"system": "slack", "tenant": TENANT, "conversation_id": "C-LEGACY", "triage": True}],
        "record_version": 1,
    }
    assert plan.key == "url-token-1"


def test_the_marker_is_the_last_change_and_nothing_authoritative_is_touched() -> None:
    plan = planned(legacy())

    assert plan.changes[-1].attribute == "record_version"
    assert not FORBIDDEN & set(written(plan))


def test_the_upgrade_adds_one_to_the_revision_before_the_marker() -> None:
    """The upgrade changes what an admin reads, so it bumps the revision; the marker stays the last change."""
    plan = planned(legacy())

    increments = [change for change in plan.changes if isinstance(change, IncrementAttribute)]
    assert increments == [IncrementAttribute("revision", 1)]
    assert plan.changes.index(increments[0]) == len(plan.changes) - 2
    assert all(isinstance(change, SetAttribute | IncrementAttribute) for change in plan.changes)


@pytest.mark.parametrize(
    ("hook_type", "triage"),
    [
        pytest.param("alert", True, id="alert"),
        pytest.param(None, True, id="missing-defaults-to-alert"),
        pytest.param("info", False, id="info"),
        pytest.param("Alert", False, id="another-spelling-has-no-buttons-today"),
    ],
)
def test_triage_follows_what_the_legacy_route_does_with_the_hook_type(hook_type: str | None, triage: bool) -> None:
    (destination,) = written(planned(legacy(hook_type=hook_type)))["destinations"]

    assert destination["triage"] is triage


def test_the_guard_refuses_a_record_another_writer_upgraded_or_changed() -> None:
    plan = planned(legacy())

    assert plan.expected == {
        "record_version": None,
        "instance_ref": None,
        "channel": "C-LEGACY",
        "hook_type": "alert",
    }


def test_a_missing_hook_type_is_guarded_as_absent() -> None:
    assert planned(legacy(hook_type=None)).expected["hook_type"] is None


@pytest.mark.parametrize("version", [1, Decimal(1), Decimal(2)])
def test_a_record_at_the_marker_or_above_is_left_alone(version: object) -> None:
    assert plan_instance_upgrade(legacy(record_version=version), TENANT, new_ref=lambda: "ref-1") is None


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        pytest.param({"channel": None}, "channel", id="no-channel"),
        pytest.param({"channel": "  "}, "channel", id="blank-channel"),
        pytest.param({"name": None}, "name", id="no-name"),
        pytest.param({"active": None}, "active", id="no-active-flag-is-inactive-today-and-active-to-the-new-reader"),
        pytest.param({"active": "yes"}, "active", id="active-not-a-flag"),
        pytest.param({"hook_type": 3}, "hook_type", id="hook-type-not-text"),
        pytest.param({"instance_ref": "ref-0"}, "instance_ref", id="reference-without-a-marker"),
        pytest.param({"record_version": "one"}, "record_version", id="marker-not-a-number"),
        pytest.param({"record_version": True}, "record_version", id="marker-a-boolean"),
        pytest.param({"record_version": Decimal("1.5")}, "record_version", id="marker-a-fraction"),
        pytest.param({"record_version": Decimal("NaN")}, "record_version", id="marker-not-a-value"),
        pytest.param({"record_version": Decimal("Infinity")}, "record_version", id="marker-infinite"),
        pytest.param({"record_version": 0}, "record_version", id="marker-below-the-first-version"),
        pytest.param({"id": None}, "id", id="no-key"),
        pytest.param({"id": "  "}, "id", id="blank-key"),
        pytest.param({"id": 7}, "id", id="key-not-text"),
    ],
)
def test_a_record_the_upgrade_cannot_map_is_named_by_field_and_creation_time(overrides: dict[str, Any], field: str) -> None:
    plan = plan_instance_upgrade(legacy(**overrides), TENANT, new_ref=lambda: "ref-1")

    assert plan == UnreadableInstance(created_at="2026-01-02 03:04:05", field=field)
    assert "url-token-1" not in repr(plan)


@pytest.mark.parametrize(
    ("created_at", "reported"),
    [
        pytest.param("2026-01-02 03:04:05.678901", "2026-01-02 03:04:05.678901", id="as-the-legacy-create-writes-it"),
        pytest.param("C-LEGACY", "unknown", id="a-channel"),
        pytest.param("url-token-1", "unknown", id="the-url-token"),
        pytest.param("2026-01-02 url-token-1", "unknown", id="a-date-with-trailing-text"),
        pytest.param(1760000000, "unknown", id="not-text"),
        pytest.param(None, "unknown", id="missing"),
    ],
)
def test_only_a_timestamp_names_an_unreadable_record(created_at: object, reported: str) -> None:
    """The creation time reaches a log, so any other stored text is withheld."""
    plan = plan_instance_upgrade(legacy(created_at=created_at, channel=None), TENANT, new_ref=lambda: "ref-1")

    assert plan == UnreadableInstance(created_at=reported, field="channel")


def test_an_upgraded_record_is_not_provisioned_until_it_has_a_protocol() -> None:
    upgraded = {**legacy(), **written(planned(legacy()))}

    assert instance_from_item(upgraded) is None


@pytest.mark.parametrize("active", [True, False])
def test_an_upgraded_record_stays_governed_by_the_legacy_active_flag(active: bool) -> None:
    """A protocol is added here only to make the record readable; the upgrade writes none."""
    upgraded = {**legacy(active=active), **written(planned(legacy(active=active))), "protocol": "legacy_slack_json"}

    instance = instance_from_item(upgraded)

    assert instance is not None
    assert (instance.state.value == "active") is active
    assert instance.owner is None
    assert [destination.conversation_id for destination in instance.destinations] == ["C-LEGACY"]
