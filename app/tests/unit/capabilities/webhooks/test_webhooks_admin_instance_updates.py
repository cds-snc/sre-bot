"""Unit tests for WebhookAdmin writes: PATCH with a field mask, disable and enable, the revision guard and the audit trail.

Instances are seeded into ``InMemoryRecordStore``; a store subclass interleaves another writer's change, or
answers as an SDK retry that found its own write, between the service's read and its guarded update. A
write naming a revision gets one attempt; one naming none (no If-Match, or ``*``) reads and plans again up
to its bound. Assertions read the stored item, the returned result, the guarded updates the store saw and
the events ``InMemoryAuditTrail`` kept.
"""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from capabilities.audit.api import AuditOutcome, AuditSurface
from capabilities.webhooks.domain.admin import InstanceField, InstancePatch, RevisionMatch
from capabilities.webhooks.domain.kinds import InstanceState, Owner, TeamConversation
from capabilities.webhooks.settings import get_webhooks_settings
from contracts.operations import OperationStatus
from contracts.operations.codes import ErrorCode
from contracts.records import SetAttribute
from contracts.workplace import WorkplaceSystem
from tests.unit.capabilities.webhooks.admin_fakes import (
    ANY_REVISION,
    CALLER,
    NOW,
    OWNER,
    Interleaved,
    admin,
    named,
    stored_instance,
)
from tests.unit.capabilities.webhooks.conftest import kind_document

pytestmark = pytest.mark.unit

APP = Path(__file__).resolve().parents[4]


def _named(name: str) -> InstancePatch:
    return InstancePatch(fields=frozenset({InstanceField.NAME}), name=name)


def _kinds(*kinds: str) -> InstancePatch:
    return InstancePatch(fields=frozenset({InstanceField.SENDER_KINDS}), sender_kinds=kinds)


def _handler_kind() -> dict[str, Any]:
    document = kind_document()
    document.update(id="key-leak", handler="notify_key_leak.revoke")
    return document


async def test_a_patch_writes_only_its_masked_fields_and_the_next_revision() -> None:
    """The name changes; kinds, owner and state stay as stored; revision 3 becomes 4 with this call's write id."""
    made = admin(stored_instance())

    result = await made.service.update(CALLER, "ref-1", _named("budget alerts"), if_match=named(3))

    stored = made.stored()
    assert result.is_success and result.data is not None
    assert (result.data.name, result.data.revision) == ("budget alerts", 4)
    assert (stored["name"], stored["revision"], stored["last_write_id"]) == ("budget alerts", 4, "write-0")
    assert (stored["sender_kinds"], stored["active"]) == (["budget-alert"], True)
    assert "state" not in stored


async def test_an_update_without_if_match_is_refused_as_precondition_required() -> None:
    made = admin(stored_instance())

    result = await made.service.update(CALLER, "ref-1", _named("other"), if_match=None)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.PRECONDITION_REQUIRED)
    assert made.stored()["name"] == "budgets"


async def test_an_if_match_other_than_the_stored_revision_is_refused() -> None:
    made = admin(stored_instance())

    result = await made.service.update(CALLER, "ref-1", _named("other"), if_match=named(2))

    assert result.error_code == ErrorCode.PRECONDITION_FAILED
    assert made.stored()["revision"] == 3


@pytest.mark.parametrize(
    ("item", "patch", "kinds"),
    [
        pytest.param(stored_instance(), _kinds("no-such-kind"), (), id="unregistered-kind"),
        pytest.param(stored_instance(), _kinds(*[f"kind-{n}" for n in range(21)]), (), id="too-many-kinds"),
        pytest.param(
            stored_instance(protocol="legacy_slack_json"), _kinds("key-leak"), (_handler_kind(),), id="handler-on-unsigned"
        ),
        pytest.param(
            stored_instance(sender_kinds=["key-leak"]),
            InstancePatch(fields=frozenset({InstanceField.PROTOCOL}), protocol="legacy_slack_json"),
            (_handler_kind(),),
            id="unsigned-under-a-handler",
        ),
        pytest.param(
            stored_instance(protocol="legacy_slack_json"),
            InstancePatch(fields=frozenset({InstanceField.TOPIC_ARNS}), topic_arns=("arn:aws:sns:ca-central-1:111122223333:t",)),
            (),
            id="topics-off-sns",
        ),
        pytest.param(
            stored_instance(),
            InstancePatch(fields=frozenset({InstanceField.PROTOCOL}), protocol="carrier_pigeon"),
            (),
            id="unknown-protocol",
        ),
        pytest.param(stored_instance(owner=None), _named("other"), (), id="unclaimed-without-owner"),
        pytest.param(stored_instance(), InstancePatch(fields=frozenset({InstanceField.OWNER})), (), id="owner-removed"),
        pytest.param(stored_instance(), _named("  "), (), id="blank-name"),
        pytest.param(
            stored_instance(),
            InstancePatch(
                fields=frozenset({InstanceField.OWNER}),
                owner=Owner(team="sre", contact=TeamConversation(WorkplaceSystem.SLACK, "T-OTHER", "C-TEAM")),
            ),
            (),
            id="owner-conversation-in-another-workspace",
        ),
        pytest.param(
            stored_instance(),
            InstancePatch(fields=frozenset({InstanceField.OWNER}), owner=Owner(team="t" * 101, contact=OWNER.contact)),
            (),
            id="owner-team-too-long",
        ),
    ],
)
async def test_a_patch_the_rules_refuse_writes_nothing(
    item: dict[str, Any], patch: InstancePatch, kinds: Sequence[dict[str, Any]]
) -> None:
    """Each refusal is INVALID_REQUEST with nothing written and one refused audit event."""
    made = admin(item, kinds=kinds)
    before = made.stored()

    result = await made.service.update(CALLER, "ref-1", patch, if_match=named(3))

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_REQUEST)
    assert made.stored() == before
    assert [(event.outcome, event.error_code) for event in made.audit.events] == [
        (AuditOutcome.REFUSED, ErrorCode.INVALID_REQUEST)
    ]


async def test_setting_an_owner_claims_an_unclaimed_instance() -> None:
    made = admin(stored_instance(owner=None))

    result = await made.service.update(
        CALLER, "ref-1", InstancePatch(fields=frozenset({InstanceField.OWNER}), owner=OWNER), if_match=named(3)
    )

    assert result.is_success
    assert made.stored()["owner"] == {"team": "sre", "contact": {"system": "slack", "tenant": "T1", "conversation_id": "C-TEAM"}}


@pytest.mark.parametrize("team", ["someone@example.org", "user:default/someone", "User:someone", " "])
def test_an_owner_is_a_team_never_a_person(team: str) -> None:
    """An email or a user entity reference names a person; a team identifier is required."""
    with pytest.raises(ValueError, match="team"):
        Owner(team=team, contact=OWNER.contact)


def test_an_owner_team_may_be_a_group_entity_reference() -> None:
    assert Owner(team="group:default/sre", contact=OWNER.contact).team == "group:default/sre"


async def test_a_lost_guard_is_a_refusal_when_another_writer_changed_the_record() -> None:
    """Another write between the read and the update bumps the revision: nothing of this call is written."""
    records = Interleaved([SetAttribute("revision", 4), SetAttribute("last_write_id", "someone-else")])
    made = admin(stored_instance(), records=records)

    result = await made.service.update(CALLER, "ref-1", _named("mine"), if_match=named(3))

    assert result.error_code == ErrorCode.PRECONDITION_FAILED
    assert (made.stored()["name"], made.stored()["revision"]) == ("budgets", 4)
    assert [event.outcome for event in made.audit.events] == [AuditOutcome.REFUSED]


async def test_a_lost_guard_is_applied_when_the_record_carries_this_calls_write_id() -> None:
    """An SDK retry that found its own write reports the guard unmet; the re-read shows this call's write id."""
    made = admin(stored_instance(), records=Interleaved(answer_lost=True))

    result = await made.service.update(CALLER, "ref-1", _named("mine"), if_match=named(3))

    assert result.is_success and result.data is not None
    assert (result.data.name, result.data.revision) == ("mine", 4)
    assert [event.outcome for event in made.audit.events] == [AuditOutcome.APPLIED]


async def test_an_applied_write_records_one_audit_event_with_the_audit_record_fields() -> None:
    made = admin(stored_instance())

    await made.service.update(CALLER, "ref-1", _named("renamed"), if_match=named(3), reason="rename\nforged line")

    [event] = made.audit.events
    assert (event.actor, event.action, event.outcome, event.surface) == (
        CALLER.actor,
        "webhooks.instance.update",
        AuditOutcome.APPLIED,
        AuditSurface.API,
    )
    assert (event.target.kind, event.target.id, event.target.revision) == ("webhook_instance", "ref-1", 4)
    assert (event.occurred_at, event.source_address, event.error_code) == (NOW, "192.0.2.10", None)
    assert event.reason == "rename\nforged line"


async def test_a_refusal_records_the_revision_it_read_and_its_error_code() -> None:
    made = admin(stored_instance())

    await made.service.update(CALLER, "ref-1", _named("x"), if_match=named(1))

    [event] = made.audit.events
    assert (event.outcome, event.error_code, event.target.revision) == (
        AuditOutcome.REFUSED,
        ErrorCode.PRECONDITION_FAILED,
        3,
    )


async def test_a_failed_audit_write_never_undoes_the_change() -> None:
    made = admin(stored_instance(), audit_fails=True)

    result = await made.service.update(CALLER, "ref-1", _named("kept"), if_match=named(3))

    assert result.is_success
    assert made.stored()["name"] == "kept"


async def test_an_unknown_instance_is_not_found_and_audited() -> None:
    made = admin(stored_instance())

    result = await made.service.disable(CALLER, "ref-unknown")

    assert result.status is OperationStatus.NOT_FOUND
    assert [(event.outcome, event.error_code) for event in made.audit.events] == [(AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)]


async def test_disable_writes_state_and_enable_writes_it_back() -> None:
    """Both write ``state``, never the legacy ``active`` flag, each under the next revision."""
    made = admin(stored_instance())

    disabled = await made.service.disable(CALLER, "ref-1", if_match=named(3))
    after_disable = made.stored()
    enabled = await made.service.enable(CALLER, "ref-1")

    assert disabled.data is not None and disabled.data.state is InstanceState.DISABLED
    assert (after_disable["state"], after_disable["revision"], after_disable["active"]) == ("disabled", 4, True)
    assert enabled.data is not None and enabled.data.state is InstanceState.ACTIVE
    assert (made.stored()["state"], made.stored()["revision"]) == ("active", 5)
    assert [event.action for event in made.audit.events] == ["webhooks.instance.disable", "webhooks.instance.enable"]


async def test_disabling_a_disabled_instance_is_a_success_without_a_write_or_an_audit_event() -> None:
    made = admin(stored_instance(state="disabled"))

    result = await made.service.disable(CALLER, "ref-1")

    assert result.is_success and result.data is not None and result.data.revision == 3
    assert "last_write_id" not in made.stored()
    assert made.audit.events == []


async def test_disable_with_a_stale_if_match_is_refused() -> None:
    made = admin(stored_instance())

    result = await made.service.disable(CALLER, "ref-1", if_match=named(2))

    assert result.error_code == ErrorCode.PRECONDITION_FAILED
    assert made.stored().get("state") is None


_TOLERATED_WRITERS = {
    # WebhookAdmin's store, and the composition root that builds it.
    "capabilities/webhooks/store.py",
    "capabilities/webhooks/providers.py",
    # TODO(TASK-37.5): the delivery observation, deleted with the legacy route.
    "capabilities/webhooks/service.py",
    # TODO(TASK-37.6.2): the instance upgrade job and the legacy admin, deleted with the legacy admin.
    "capabilities/webhooks/entrypoints/instance_upgrade_job.py",
}


async def test_a_star_matches_whatever_revision_is_stored() -> None:
    made = admin(stored_instance())

    result = await made.service.update(CALLER, "ref-1", _named("mine"), if_match=ANY_REVISION)

    assert result.is_success and result.data is not None
    assert (result.data.name, result.data.revision) == ("mine", 4)


async def test_tags_the_api_never_issued_match_no_revision() -> None:
    made = admin(stored_instance())

    result = await made.service.update(CALLER, "ref-1", _named("mine"), if_match=RevisionMatch())

    assert result.error_code == ErrorCode.PRECONDITION_FAILED
    assert made.stored()["name"] == "budgets"


async def test_a_lost_guard_on_a_disable_naming_a_revision_is_never_planned_again() -> None:
    records = Interleaved([SetAttribute("revision", 4), SetAttribute("last_write_id", "someone-else")])
    made = admin(stored_instance(), records=records)

    result = await made.service.disable(CALLER, "ref-1", if_match=named(3))

    assert result.error_code == ErrorCode.PRECONDITION_FAILED
    assert records.guarded_updates == 1
    assert "state" not in made.stored()


async def test_a_disable_naming_no_revision_reads_and_plans_again_after_another_writer() -> None:
    """Another writer renames the instance between the read and the write; the second attempt disables it."""
    records = Interleaved([SetAttribute("name", "theirs"), SetAttribute("revision", 4), SetAttribute("last_write_id", "w")])
    made = admin(stored_instance(), records=records)

    result = await made.service.disable(CALLER, "ref-1")

    assert result.is_success and result.data is not None
    assert (result.data.state, result.data.revision, result.data.name) == (InstanceState.DISABLED, 5, "theirs")
    assert records.guarded_updates == 2
    assert [event.outcome for event in made.audit.events] == [AuditOutcome.APPLIED]


async def test_a_star_update_plans_its_mask_again_over_the_other_writers_change() -> None:
    records = Interleaved([SetAttribute("sender_kinds", []), SetAttribute("revision", 4), SetAttribute("last_write_id", "w")])
    made = admin(stored_instance(), records=records)

    result = await made.service.update(CALLER, "ref-1", _named("mine"), if_match=ANY_REVISION)

    assert result.is_success and result.data is not None
    assert (result.data.name, result.data.sender_kinds, result.data.revision) == ("mine", (), 5)


async def test_a_disable_that_finds_the_instance_disabled_on_the_second_read_writes_nothing() -> None:
    """Another writer disables the instance first: the second read plans no write, and no event is recorded."""
    records = Interleaved([SetAttribute("state", "disabled"), SetAttribute("revision", 4), SetAttribute("last_write_id", "w")])
    made = admin(stored_instance(), records=records)

    result = await made.service.disable(CALLER, "ref-1")

    assert result.is_success and result.data is not None
    assert (result.data.state, result.data.revision) == (InstanceState.DISABLED, 4)
    assert (made.stored()["last_write_id"], records.guarded_updates) == ("w", 1)
    assert made.audit.events == []


async def test_a_write_naming_no_revision_is_a_write_conflict_past_its_attempts() -> None:
    """Another writer moves the revision ahead of every attempt: after the bound, nothing of this call is written."""
    attempts = get_webhooks_settings().admin_write_attempts
    records = Interleaved(
        lambda n: [SetAttribute("revision", 10 + n), SetAttribute("last_write_id", "someone-else")], times=attempts
    )
    made = admin(stored_instance(), records=records)

    result = await made.service.disable(CALLER, "ref-1")

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.WRITE_CONFLICT)
    assert records.guarded_updates == attempts
    assert "state" not in made.stored()
    assert [(event.outcome, event.error_code) for event in made.audit.events] == [
        (AuditOutcome.REFUSED, ErrorCode.WRITE_CONFLICT)
    ]


def test_only_the_tolerated_modules_open_the_instances_table() -> None:
    """A module that builds the instances table is a possible writer; the set only shrinks."""
    opening = {
        path.relative_to(APP).as_posix()
        for path in APP.rglob("*.py")
        if ".venv" not in path.parts and "tests" not in path.parts and re.search(r"\binstances_table\(", path.read_text())
    }

    assert opening <= _TOLERATED_WRITERS
