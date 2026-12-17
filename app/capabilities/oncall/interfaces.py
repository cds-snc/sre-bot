"""The Protocols capabilities.oncall's service and rotations source depend on, implemented in adapters/ and managed.py."""

from collections.abc import Mapping
from datetime import date, datetime
from typing import Protocol

from capabilities.oncall.domain import OnCallPerson, Override, Schedule, SchedulePurpose, ScheduleReference
from contracts.operations.result import OperationResult


class ScheduleSource(Protocol):
    """One schedule source system; the service routes a reference to it by ``ScheduleReference.system``."""

    async def on_call_now(
        self, reference: ScheduleReference, *, rotation: str | None = None
    ) -> OperationResult[tuple[OnCallPerson, ...]]:
        """Return who is on call now for the schedule, optionally for one named rotation."""
        ...

    async def get_schedule(self, reference: ScheduleReference, *, horizon_weeks: int = 12) -> OperationResult[Schedule]:
        """Return the schedule with its shifts through the horizon."""
        ...

    async def schedule_purpose(self, reference: ScheduleReference) -> OperationResult[SchedulePurpose]:
        """Return what the schedule is for, as its source holds it."""
        ...

    async def coverage_resumes(self, reference: ScheduleReference) -> OperationResult[datetime | None]:
        """Return when coverage starts again after a gap, ``None`` while covered or when the source does not know."""
        ...

    async def list_schedules(self) -> OperationResult[tuple[ScheduleReference, ...]]:
        """Return the schedules the source itself knows."""
        ...


class OverrideReader(Protocol):
    """Reads a self-managed rotation's stored overrides; ``RotationAdmin`` implements it over managed content."""

    async def overrides(self, handle: str) -> OperationResult[Mapping[date, Override]]:
        """Return the rotation's live overrides keyed by shift start date; an unreadable item is skipped."""
        ...


class ConversationPoster(Protocol):
    """Posts the on-call capability's messages in Slack: a channel post, a direct message, a user's language."""

    async def post(self, channel_id: str, text: str) -> OperationResult[None]:
        """Join the public channel when needed and post ``text``.

        A channel the bot cannot post in (private without the bot, archived, unknown) is
        ``PERMANENT_ERROR`` ``CONVERSATION_NOT_WRITABLE``; a rate limit is ``TRANSIENT_ERROR``
        ``RATE_LIMITED``; an outcome Slack did not confirm is another ``TRANSIENT_ERROR``.
        """
        ...

    async def direct_message(self, user_id: str, text: str) -> OperationResult[None]:
        """Send ``text`` to the user in a direct message."""
        ...

    async def user_locale(self, user_id: str) -> OperationResult[str]:
        """Return the locale Slack names for the user."""
        ...


class PostClaims(Protocol):
    """Claims that make a post happen once across replicas (decisions/reliability.md, idempotency)."""

    async def claim(self, key: str) -> str | None:
        """Claim ``key``; the claim token when this caller now holds it, ``None`` when it is taken or completed."""
        ...

    async def complete(self, key: str, claim_token: str) -> None:
        """Mark ``key`` done, so no later run posts it again."""
        ...

    async def release(self, key: str, claim_token: str) -> None:
        """Free ``key`` so the next run may try again."""
        ...
