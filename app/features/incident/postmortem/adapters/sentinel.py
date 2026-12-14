"""The postmortem meeting events sent to Sentinel through the legacy client.

TODO(TASK-191): map them to audit records on the audit capability's sink. The
scheduled event keeps the legacy name ``incident_retro_scheduled`` so Sentinel
queries keyed on ``event`` keep working; it is sent once per booked or recreated
meeting (the legacy sent it when the button was pressed, with the whole request
body). ``incident_retro_rescheduled`` is sent once per moved meeting and
``incident_retro_cancelled`` once per cancelled one. Each message
holds only the incident, conversation, user, meeting and time, plus a move's
previous and new start (decisions/observability.md).
"""

import asyncio

from features.incident.postmortem.interfaces import MeetingCancelledEvent, MeetingRescheduledEvent, MeetingScheduledEvent
from integrations.sentinel.client import log_to_sentinel

RETRO_SCHEDULED = "incident_retro_scheduled"
RETRO_RESCHEDULED = "incident_retro_rescheduled"
RETRO_CANCELLED = "incident_retro_cancelled"


class SentinelPostmortemEventSink:
    """Send the event with ``log_to_sentinel``, which logs a failed send and never raises."""

    async def send_meeting_scheduled(self, event: MeetingScheduledEvent) -> None:
        """Send ``incident_retro_scheduled`` with the minimal message, off the event loop."""
        message = {
            "incident_id": event.incident_id,
            "conversation_id": event.conversation_id,
            "user_id": event.user_id,
            "meeting_id": event.meeting_id,
            "at": event.at.isoformat(),
        }
        await asyncio.to_thread(log_to_sentinel, RETRO_SCHEDULED, message)

    async def send_meeting_rescheduled(self, event: MeetingRescheduledEvent) -> None:
        """Send ``incident_retro_rescheduled`` with the minimal message and the move, off the event loop."""
        message = {
            "incident_id": event.incident_id,
            "conversation_id": event.conversation_id,
            "user_id": event.user_id,
            "meeting_id": event.meeting_id,
            "previous_start": event.previous_start.isoformat(),
            "start": event.start.isoformat(),
            "at": event.at.isoformat(),
        }
        await asyncio.to_thread(log_to_sentinel, RETRO_RESCHEDULED, message)

    async def send_meeting_cancelled(self, event: MeetingCancelledEvent) -> None:
        """Send ``incident_retro_cancelled`` with the minimal message, off the event loop."""
        message = {
            "incident_id": event.incident_id,
            "conversation_id": event.conversation_id,
            "user_id": event.user_id,
            "meeting_id": event.meeting_id,
            "at": event.at.isoformat(),
        }
        await asyncio.to_thread(log_to_sentinel, RETRO_CANCELLED, message)
