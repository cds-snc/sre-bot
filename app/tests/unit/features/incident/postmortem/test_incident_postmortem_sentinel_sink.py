"""``SentinelPostmortemEventSink``: the scheduled, rescheduled and cancelled events' wire shape and their failure handling.

The Sentinel client's ``send_event`` is the external edge, replaced by a recorder
or a raising stub. Assertions are on the payload Sentinel would receive: the event
name ``incident_retro_scheduled`` that existing queries read, and only the
incident, conversation, user, meeting and time (never a request body), plus the
previous and new start of a rescheduled meeting under ``incident_retro_rescheduled``; a cancelled
one is ``incident_retro_cancelled`` with the scheduled event's fields. A failed send is absorbed, since a booking must never fail on its event.
"""

from datetime import UTC, datetime
from typing import Any

import pytest

from features.incident.postmortem.adapters.sentinel import SentinelPostmortemEventSink
from features.incident.postmortem.interfaces import MeetingCancelledEvent, MeetingRescheduledEvent, MeetingScheduledEvent
from integrations.sentinel import client as sentinel_client

pytestmark = pytest.mark.unit

EVENT = MeetingScheduledEvent(
    incident_id="inc-1",
    conversation_id="C0INCIDENT",
    user_id="U0ASKER",
    meeting_id="abc123",
    at=datetime(2026, 12, 1, 15, 0, tzinfo=UTC),
)


async def test_the_event_keeps_its_name_and_carries_only_the_named_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(sentinel_client, "send_event", lambda payload: sent.append(payload) or True)

    await SentinelPostmortemEventSink().send_meeting_scheduled(EVENT)

    assert sent == [
        {
            "event": "incident_retro_scheduled",
            "message": {
                "incident_id": "inc-1",
                "conversation_id": "C0INCIDENT",
                "user_id": "U0ASKER",
                "meeting_id": "abc123",
                "at": "2026-12-01T15:00:00+00:00",
            },
        }
    ]


async def test_a_failed_send_is_absorbed(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(payload: Any) -> bool:
        raise ConnectionError("sentinel unreachable")

    monkeypatch.setattr(sentinel_client, "send_event", refuse)

    await SentinelPostmortemEventSink().send_meeting_scheduled(EVENT)


RESCHEDULED = MeetingRescheduledEvent(
    incident_id="inc-1",
    conversation_id="C0INCIDENT",
    user_id="U0IC",
    meeting_id="abc123",
    previous_start=datetime(2026, 12, 2, 18, 0, tzinfo=UTC),
    start=datetime(2026, 12, 3, 19, 0, tzinfo=UTC),
    at=datetime(2026, 12, 1, 15, 0, tzinfo=UTC),
)


async def test_a_reschedule_is_its_own_event_with_the_previous_and_new_start(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(sentinel_client, "send_event", lambda payload: sent.append(payload) or True)

    await SentinelPostmortemEventSink().send_meeting_rescheduled(RESCHEDULED)

    assert sent == [
        {
            "event": "incident_retro_rescheduled",
            "message": {
                "incident_id": "inc-1",
                "conversation_id": "C0INCIDENT",
                "user_id": "U0IC",
                "meeting_id": "abc123",
                "previous_start": "2026-12-02T18:00:00+00:00",
                "start": "2026-12-03T19:00:00+00:00",
                "at": "2026-12-01T15:00:00+00:00",
            },
        }
    ]


async def test_a_failed_reschedule_send_is_absorbed(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(payload: Any) -> bool:
        raise ConnectionError("sentinel unreachable")

    monkeypatch.setattr(sentinel_client, "send_event", refuse)

    await SentinelPostmortemEventSink().send_meeting_rescheduled(RESCHEDULED)


CANCELLED = MeetingCancelledEvent(
    incident_id="inc-1",
    conversation_id="C0INCIDENT",
    user_id="U0IC",
    meeting_id="abc123",
    at=datetime(2026, 12, 1, 15, 0, tzinfo=UTC),
)


async def test_a_cancel_is_its_own_event_with_the_minimal_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(sentinel_client, "send_event", lambda payload: sent.append(payload) or True)

    await SentinelPostmortemEventSink().send_meeting_cancelled(CANCELLED)

    assert sent == [
        {
            "event": "incident_retro_cancelled",
            "message": {
                "incident_id": "inc-1",
                "conversation_id": "C0INCIDENT",
                "user_id": "U0IC",
                "meeting_id": "abc123",
                "at": "2026-12-01T15:00:00+00:00",
            },
        }
    ]


async def test_a_failed_cancel_send_is_absorbed(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(payload: Any) -> bool:
        raise ConnectionError("sentinel unreachable")

    monkeypatch.setattr(sentinel_client, "send_event", refuse)

    await SentinelPostmortemEventSink().send_meeting_cancelled(CANCELLED)
