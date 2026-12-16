"""``update_fields``: the record first, then the list row on a time change, then the notice.

Runs over the core in-memory fakes (incident store with its timeline, list projection, conversation),
which the core parity suites hold to the adapters' rules; a test-local subclass fails
one port or records the call order. Assertions read the fakes back in domain terms
(the stored fields, the timeline entries, the list rows, the channel's posts) and the
list and channel stages the service returns, since the entry point renders its
private lines from them. Only the three times are on the list (F to J), so only a
change naming one of them rewrites the row.

The record is the commit point (decisions/incident-management.md): a refused command
check or a failed record write writes and posts nothing; a failed list write or a
failed or skipped notice is reported and never rolls the record back.

Turning the security flag off lowers who may see the incident, so only a holder of a
configured role may (decisions/incident-coordination.md); turning it on is open to
everyone. The audit log line is asserted on captured structlog events.

Turning it on never converts the channel (only a person can on Slack): when the caller
gives a reminder and the channel is public, the reminder follows the notice. A
check that fails posts no reminder and is logged.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from features.incident.common.vocabulary import IncidentRole, IncidentStatus, Severity
from features.incident.core.adapters.in_memory import (
    InMemoryIncidentConversation,
    InMemoryIncidentListProjection,
    InMemoryIncidentStore,
)
from features.incident.core.api import ConversationReference, Incident, IncidentChanges, MessageReference
from features.incident.response.service.card import CardProjector
from features.incident.response.service.fields import FieldsChange, update_fields
from features.incident.response.service.status import StageOutcome
from tests.factories.incident import incident_on, slack_conversation
from tests.factories.incident_card import bind_with_card, card_projector

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0INCIDENT"
INCIDENT_ID = "inc-1"
USER_ID = "U0INVOKER"
AT = datetime(2026, 11, 17, 15, 0, tzinfo=UTC)
NOTICE = "<@U0INVOKER> has updated the field severity to sev-1"


def _store(incident: Incident | None = None) -> InMemoryIncidentStore:
    store = InMemoryIncidentStore()
    store.seed(incident or replace(incident_on(CHANNEL_ID, INCIDENT_ID), severity=Severity.SEV2))
    return store


async def _update(
    store: InMemoryIncidentStore,
    conversations: InMemoryIncidentConversation,
    changes: IncidentChanges,
    *,
    channel_id: str = CHANNEL_ID,
    projection: InMemoryIncidentListProjection | None = None,
    by: str = USER_ID,
    security_flag_change_roles: tuple[IncidentRole, ...] = (IncidentRole.INCIDENT_COMMANDER,),
    public_reminder: str | None = None,
    cards: CardProjector | None = None,
) -> OperationResult[FieldsChange]:
    return await update_fields(
        store,
        projection or InMemoryIncidentListProjection(),
        conversations,
        slack_conversation(channel_id),
        changes,
        by=by,
        at=AT,
        notice=NOTICE,
        security_flag_change_roles=security_flag_change_roles,
        public_reminder=public_reminder,
        cards=cards,
    )


def _changed(result: OperationResult[FieldsChange]) -> FieldsChange:
    assert result.is_success and result.data is not None, result
    return result.data


async def _stored(store: InMemoryIncidentStore) -> Incident:
    found = await store.get(INCIDENT_ID)
    assert found.data is not None
    return found.data


def _posts(conversations: InMemoryIncidentConversation) -> tuple[str, ...]:
    return tuple(conversations.posts_in(slack_conversation(CHANNEL_ID)))


async def test_a_field_update_writes_the_record_then_tells_the_channel() -> None:
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    change = _changed(await _update(store, conversations, IncidentChanges(severity=Severity.SEV1)))

    assert (await _stored(store)).severity is Severity.SEV1
    assert change.incident.severity is Severity.SEV1
    assert change.channel.outcome is StageOutcome.DONE
    assert _posts(conversations) == (NOTICE,)


async def test_a_severity_change_appends_its_timeline_entry() -> None:
    store = _store()

    _changed(await _update(store, InMemoryIncidentConversation(open_ids=[CHANNEL_ID]), IncidentChanges(severity=Severity.SEV1)))

    [entry] = store.timeline.entries(INCIDENT_ID)
    assert (entry.posted_at, entry.author) == (AT, USER_ID)


async def test_times_and_the_security_flag_are_written_and_cleared() -> None:
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])
    detected = datetime(2026, 10, 1, 13, 30, tzinfo=UTC)

    _changed(await _update(store, conversations, IncidentChanges(detected_at=detected, security_incident=True)))
    _changed(await _update(store, conversations, IncidentChanges(severity=None)))

    stored = await _stored(store)
    assert (stored.detected_at, stored.security_incident, stored.severity) == (detected, True, None)
    assert store.timeline.entries(INCIDENT_ID) != ()


async def test_the_record_is_written_before_the_notice() -> None:
    calls: list[str] = []

    class Store(InMemoryIncidentStore):
        async def update_fields(
            self,
            incident_id: str,
            changes: IncidentChanges,
            *,
            by: str,
            at: datetime,
            expected: Mapping[str, object] | None = None,
        ) -> OperationResult[Incident]:
            calls.append("record")
            return await super().update_fields(incident_id, changes, by=by, at=at, expected=expected)

    class Conversation(InMemoryIncidentConversation):
        async def post(self, conversation: ConversationReference, text: str, *, blocks=()) -> OperationResult[MessageReference]:  # type: ignore[no-untyped-def]
            calls.append("channel")
            return await super().post(conversation, text, blocks=blocks)

    store = Store()
    store.seed(incident_on(CHANNEL_ID, INCIDENT_ID))

    _changed(await _update(store, Conversation(open_ids=[CHANNEL_ID]), IncidentChanges(security_incident=True)))

    assert calls == ["record", "channel"]


async def test_a_conversation_of_no_incident_is_refused_and_nothing_is_written_or_posted() -> None:
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID, "C0OTHER"])

    result = await _update(store, conversations, IncidentChanges(severity=Severity.SEV1), channel_id="C0OTHER")

    assert result.error_code == ErrorCode.NOT_AN_INCIDENT
    assert (await _stored(store)).severity is Severity.SEV2
    assert _posts(conversations) == ()


async def test_a_failed_record_write_posts_nothing() -> None:
    class Store(InMemoryIncidentStore):
        async def update_fields(
            self,
            incident_id: str,
            changes: IncidentChanges,
            *,
            by: str,
            at: datetime,
            expected: Mapping[str, object] | None = None,
        ) -> OperationResult[Incident]:
            return OperationResult.permanent_error("conflict", ErrorCode.INCIDENT_RECORD_CONFLICT)

    store = Store()
    store.seed(incident_on(CHANNEL_ID, INCIDENT_ID))
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    result = await _update(store, conversations, IncidentChanges(severity=Severity.SEV1))

    assert result.error_code == ErrorCode.INCIDENT_RECORD_CONFLICT
    assert _posts(conversations) == ()


async def test_an_unwritable_conversation_skips_the_notice_and_keeps_the_record() -> None:
    store = _store()
    conversations = InMemoryIncidentConversation(archived_ids=[CHANNEL_ID])

    change = _changed(await _update(store, conversations, IncidentChanges(severity=Severity.SEV1)))

    assert (change.channel.outcome, change.channel.reason) == (StageOutcome.SKIPPED, "not_writable")
    assert (await _stored(store)).severity is Severity.SEV1


async def test_a_failed_notice_is_reported_and_the_record_is_kept() -> None:
    class Conversation(InMemoryIncidentConversation):
        async def post(self, conversation: ConversationReference, text: str, *, blocks=()) -> OperationResult[MessageReference]:  # type: ignore[no-untyped-def]
            return OperationResult.transient_error("slack down")

    store = _store()

    change = _changed(await _update(store, Conversation(open_ids=[CHANNEL_ID]), IncidentChanges(severity=Severity.SEV1)))

    assert change.channel.outcome is StageOutcome.FAILED
    assert (await _stored(store)).severity is Severity.SEV1


async def test_repeating_a_value_writes_no_change_and_posts_the_notice_again() -> None:
    """A replay changes no stored value and reruns the notice, as the legacy update announced every submission."""
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])
    _changed(await _update(store, conversations, IncidentChanges(severity=Severity.SEV1)))

    change = _changed(await _update(store, conversations, IncidentChanges(severity=Severity.SEV1)))

    assert change.incident.severity is Severity.SEV1
    assert len(store.timeline.entries(INCIDENT_ID)) == 1
    assert _posts(conversations) == (NOTICE, NOTICE)


async def test_a_naive_time_is_a_programming_error() -> None:
    with pytest.raises(ValueError):
        await update_fields(
            _store(),
            InMemoryIncidentListProjection(),
            InMemoryIncidentConversation(open_ids=[CHANNEL_ID]),
            slack_conversation(CHANNEL_ID),
            IncidentChanges(security_incident=True),
            by=USER_ID,
            at=datetime(2026, 11, 17, 15, 0),  # noqa: DTZ001 -- the naive time under test
            notice=NOTICE,
            security_flag_change_roles=(IncidentRole.INCIDENT_COMMANDER,),
        )


@pytest.mark.parametrize(
    "changes",
    [
        IncidentChanges(impact_started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)),
        IncidentChanges(detected_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)),
        IncidentChanges(impact_ended_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)),
    ],
    ids=["impact-start", "detection", "impact-end"],
)
async def test_a_time_change_rewrites_the_list_row(changes: IncidentChanges) -> None:
    """Each of the three times is on the list, so its change writes the incident's row with the new time."""
    projection = InMemoryIncidentListProjection()

    change = _changed(
        await _update(_store(), InMemoryIncidentConversation(open_ids=[CHANNEL_ID]), changes, projection=projection)
    )

    assert change.projection.outcome is StageOutcome.DONE
    (row,) = projection.rows
    assert "2026-10-01 09:00" in row[5:8]
    assert row[10] == INCIDENT_ID


async def test_a_change_without_a_time_leaves_the_list_alone() -> None:
    """Severity and the security flag are not on the list: the list stage is skipped and nothing is written."""
    projection = InMemoryIncidentListProjection()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    change = _changed(
        await _update(
            _store(), conversations, IncidentChanges(severity=Severity.SEV1, security_incident=True), projection=projection
        )
    )

    assert change.projection.outcome is StageOutcome.SKIPPED
    assert projection.rows == []


async def test_a_failed_list_write_is_reported_and_the_record_and_notice_stand() -> None:
    """The list follower's failure is the projection stage's; the record keeps the time and the notice is posted."""
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])
    detected = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
    failing = InMemoryIncidentListProjection(fail_with=OperationResult.transient_error("sheets down"))

    change = _changed(await _update(store, conversations, IncidentChanges(detected_at=detected), projection=failing))

    assert change.projection.outcome is StageOutcome.FAILED
    assert (await _stored(store)).detected_at == detected
    assert _posts(conversations) == (NOTICE,)


async def test_the_list_row_is_written_after_the_record_and_before_the_notice() -> None:
    """The record is the commit point; the list follower runs next, then the notice, as in a status change."""
    calls: list[str] = []

    class Store(InMemoryIncidentStore):
        async def update_fields(
            self,
            incident_id: str,
            changes: IncidentChanges,
            *,
            by: str,
            at: datetime,
            expected: Mapping[str, object] | None = None,
        ) -> OperationResult[Incident]:
            calls.append("record")
            return await super().update_fields(incident_id, changes, by=by, at=at, expected=expected)

    class Projection(InMemoryIncidentListProjection):
        async def update_times(self, incident: Incident) -> OperationResult[None]:
            calls.append("list")
            return await super().update_times(incident)

    class Conversation(InMemoryIncidentConversation):
        async def post(self, conversation: ConversationReference, text: str, *, blocks=()) -> OperationResult[MessageReference]:  # type: ignore[no-untyped-def]
            calls.append("channel")
            return await super().post(conversation, text, blocks=blocks)

    store = Store()
    store.seed(incident_on(CHANNEL_ID, INCIDENT_ID))

    _changed(
        await _update(
            store,
            Conversation(open_ids=[CHANNEL_ID]),
            IncidentChanges(impact_ended_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)),
            projection=Projection(),
        )
    )

    assert calls == ["record", "list", "channel"]


async def test_a_time_change_keeps_a_status_the_list_already_shows() -> None:
    """The list follower writes the times only: a status already in the row's D is left as it is."""
    projection = InMemoryIncidentListProjection()
    store = _store()
    stored = await _stored(store)
    await projection.update_status(stored, IncidentStatus.CLOSED)

    _changed(
        await _update(
            store,
            InMemoryIncidentConversation(open_ids=[CHANNEL_ID]),
            IncidentChanges(detected_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)),
            projection=projection,
        )
    )

    (row,) = projection.rows
    assert (row[3], row[6]) == ("Closed", "2026-10-01 09:00")


COMMANDER = "U0COMMANDER"
DECLARER = "U0DECLARER"


def _security_store(**attributes: Any) -> InMemoryIncidentStore:
    return _store(replace(incident_on(CHANNEL_ID, INCIDENT_ID, security_incident=True), **attributes))


@pytest.mark.parametrize(
    ("held", "by", "role"),
    [
        ({"incident_commander": COMMANDER}, COMMANDER, "incident_commander"),
        ({}, DECLARER, None),
        ({"operations_lead": COMMANDER}, DECLARER, None),
    ],
    ids=["commander", "declarer-with-no-role-held", "declarer-with-only-another-role-held"],
)
async def test_an_allowed_person_turns_the_security_flag_off_and_the_change_is_logged(
    held: dict[str, str], by: str, role: str | None
) -> None:
    store = _security_store(**held)
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    with capture_logs() as logs:
        _changed(await _update(store, conversations, IncidentChanges(security_incident=False), by=by))

    assert (await _stored(store)).security_incident is False
    assert _posts(conversations) == (NOTICE,)
    [logged] = [entry for entry in logs if entry["event"] == "incident_security_flag_changed"]
    assert (logged["incident_id"], logged["user_id"], logged["security_incident"], logged["role"]) == (
        INCIDENT_ID,
        by,
        False,
        role,
    )


@pytest.mark.parametrize("by", [USER_ID, DECLARER])
async def test_turning_the_security_flag_off_without_the_role_writes_and_posts_nothing(by: str) -> None:
    """The declarer is refused too while somebody holds the role."""
    store = _security_store(incident_commander=COMMANDER)
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    with capture_logs() as logs:
        result = await _update(store, conversations, IncidentChanges(security_incident=False, severity=Severity.SEV1), by=by)

    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    stored = await _stored(store)
    assert (stored.security_incident, stored.severity) == (True, None)
    assert _posts(conversations) == ()
    assert [entry["event"] for entry in logs] == ["incident_role_refused"]


@pytest.mark.parametrize(
    ("before", "by", "meanwhile"),
    [
        ({"incident_commander": COMMANDER}, COMMANDER, {"incident_commander": "U0NEW"}),
        ({}, DECLARER, {"incident_commander": "U0NEW"}),
        ({"security_incident": False}, USER_ID, {"security_incident": True}),
    ],
    ids=["role-handed-over", "role-taken-from-the-declarer", "flag-turned-on"],
)
async def test_a_change_between_the_role_check_and_the_write_leaves_the_security_flag_on(
    before: dict[str, Any], by: str, meanwhile: dict[str, Any]
) -> None:
    """The store changes the record as another writer would, once the service has checked and before it writes."""

    class RacedStore(InMemoryIncidentStore):
        async def update_fields(self, incident_id: str, *args: Any, **kwargs: Any) -> OperationResult[Incident]:
            current = (await self.get(incident_id)).data
            assert current is not None
            self.seed(replace(current, **meanwhile))
            return await super().update_fields(incident_id, *args, **kwargs)

    store = RacedStore()
    store.seed(replace(incident_on(CHANNEL_ID, INCIDENT_ID, security_incident=True), **before))
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    result = await _update(store, conversations, IncidentChanges(security_incident=False), by=by)

    assert result.error_code == ErrorCode.INCIDENT_RECORD_CONFLICT
    assert (await _stored(store)).security_incident is True
    assert _posts(conversations) == ()


async def test_the_roles_that_turn_the_security_flag_off_are_the_ones_given() -> None:
    store = _security_store(incident_commander=COMMANDER, policy_lead=USER_ID)

    _changed(
        await _update(
            store,
            InMemoryIncidentConversation(open_ids=[CHANNEL_ID]),
            IncidentChanges(security_incident=False),
            security_flag_change_roles=(IncidentRole.POLICY_LEAD,),
        )
    )

    assert (await _stored(store)).security_incident is False


async def test_anyone_turns_the_security_flag_on_and_the_change_is_logged() -> None:
    store = _store(replace(incident_on(CHANNEL_ID, INCIDENT_ID), incident_commander=COMMANDER))

    with capture_logs() as logs:
        _changed(
            await _update(
                store, InMemoryIncidentConversation(open_ids=[CHANNEL_ID]), IncidentChanges(security_incident=True), by=USER_ID
            )
        )

    assert (await _stored(store)).security_incident is True
    [logged] = [entry for entry in logs if entry["event"] == "incident_security_flag_changed"]
    assert (logged["user_id"], logged["security_incident"]) == (USER_ID, True)


@pytest.mark.parametrize("flag", [True, False])
async def test_repeating_the_security_flag_needs_no_role_and_logs_no_change(flag: bool) -> None:
    store = _store(replace(incident_on(CHANNEL_ID, INCIDENT_ID, security_incident=flag), incident_commander=COMMANDER))

    with capture_logs() as logs:
        _changed(
            await _update(store, InMemoryIncidentConversation(open_ids=[CHANNEL_ID]), IncidentChanges(security_incident=flag))
        )

    assert (await _stored(store)).security_incident is flag
    assert "incident_security_flag_changed" not in [entry["event"] for entry in logs]


async def test_another_field_of_a_security_incident_needs_no_role() -> None:
    store = _security_store(incident_commander=COMMANDER)

    _changed(await _update(store, InMemoryIncidentConversation(open_ids=[CHANNEL_ID]), IncidentChanges(severity=Severity.SEV1)))

    assert (await _stored(store)).severity is Severity.SEV1


REMINDER = "This channel is still public"
FLAG_ON = IncidentChanges(security_incident=True)


async def test_turning_the_flag_on_in_a_public_channel_posts_the_reminder_after_the_notice() -> None:
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])

    _changed(await _update(_store(), conversations, FLAG_ON, public_reminder=REMINDER))

    assert _posts(conversations) == (NOTICE, REMINDER)


async def test_turning_the_flag_on_in_a_private_channel_posts_no_reminder() -> None:
    conversations = InMemoryIncidentConversation(private_ids=[CHANNEL_ID])

    _changed(await _update(_store(), conversations, FLAG_ON, public_reminder=REMINDER))

    assert _posts(conversations) == (NOTICE,)


@pytest.mark.parametrize(
    ("was_on", "changes", "reminder"),
    [
        (False, FLAG_ON, None),
        (True, FLAG_ON, REMINDER),
        (False, IncidentChanges(severity=Severity.SEV1), REMINDER),
        (True, IncidentChanges(security_incident=False), REMINDER),
    ],
    ids=["no_reminder_given", "already_on", "another_field", "turned_off"],
)
async def test_no_reminder_unless_the_flag_is_turned_on_and_one_is_given(
    was_on: bool, changes: IncidentChanges, reminder: str | None
) -> None:
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])
    incident = replace(incident_on(CHANNEL_ID, INCIDENT_ID), security_incident=was_on, incident_commander=USER_ID)

    _changed(await _update(_store(incident), conversations, changes, public_reminder=reminder))

    assert _posts(conversations) == (NOTICE,)


async def test_a_failed_privacy_check_keeps_the_change_posts_no_reminder_and_is_logged() -> None:
    class Unchecked(InMemoryIncidentConversation):
        async def is_private(self, conversation: ConversationReference) -> OperationResult[bool]:
            return OperationResult.transient_error("Slack read timed out", "ratelimited")

    store = _store()
    conversations = Unchecked(open_ids=[CHANNEL_ID])

    with capture_logs() as logs:
        _changed(await _update(store, conversations, FLAG_ON, public_reminder=REMINDER))

    assert (await _stored(store)).security_incident is True
    assert _posts(conversations) == (NOTICE,)
    [failed] = [log for log in logs if log["event"] == "incident_fields_stage_failed"]
    assert (failed["stage"], failed["error_code"]) == ("public_reminder", "ratelimited")


async def test_with_a_card_the_card_is_refreshed_and_the_notice_replies_in_its_thread() -> None:
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])
    card = await bind_with_card(store, conversations, CHANNEL_ID, INCIDENT_ID)
    store.seed(replace(await _stored(store), title="Renamed"))

    change = _changed(
        await _update(store, conversations, IncidentChanges(severity=Severity.SEV1), cards=card_projector(store, conversations))
    )

    assert conversations.message(card).text == "Renamed | Open"
    assert conversations.replies_to(card) == (NOTICE,)
    assert change.card.outcome is StageOutcome.DONE


async def test_with_a_card_the_public_channel_reminder_stays_top_level() -> None:
    """The reminder asks people in the channel to act, so it is not hidden in the card's thread."""
    store = _store()
    conversations = InMemoryIncidentConversation(open_ids=[CHANNEL_ID])
    card = await bind_with_card(store, conversations, CHANNEL_ID, INCIDENT_ID)

    _changed(await _update(store, conversations, FLAG_ON, public_reminder=REMINDER, cards=card_projector(store, conversations)))

    assert conversations.replies_to(card) == (NOTICE,)
    assert _posts(conversations)[-1] == REMINDER
