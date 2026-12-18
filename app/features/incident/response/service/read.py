"""Read incidents for a caller who may read them, answering only what that caller may see.

A hidden incident is indistinguishable from one that does not exist: the single read gives the same
result, and a listing neither returns a short page for it nor names it in a page token
(decisions/incident-coordination.md). A security incident is seen by its members and by callers who
may read security incidents. Membership is asked first, for each security incident read, since it is
the bot's own record; whether the caller may read security incidents is asked only once a security
incident was read that the caller is no member of, since that check goes to the identity provider.
"""

import base64
import binascii
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from contracts.operations import ErrorCode, OperationResult
from features.incident.core.api import Incident, IncidentStore, IncidentViewer, OpenIncident, can_view, no_such_incident

# Answers whether the caller may read security incidents; a check that could not be made answers no.
type RestrictedCheck = Callable[[], Awaitable[bool]]
# Answers whether the caller is a member of the incident; a check that could not be made answers no.
type MemberCheck = Callable[[Incident], Awaitable[bool]]


async def _no_member(incident: Incident) -> bool:
    return False


_TOKEN_VERSION = 1
# The precision of a stored opening time, so "before this" can include the instant itself.
_INSTANT = timedelta(microseconds=1)


@dataclass(frozen=True)
class PageSizes:
    """How many incidents a page holds when none is asked for, and at most."""

    default: int
    maximum: int


@dataclass(frozen=True)
class IncidentPage:
    """One page of open incidents and the token of the next, ``None`` on the last one."""

    incidents: tuple[Incident, ...]
    next_page_token: str | None


@dataclass(frozen=True)
class _Position:
    """Where a page ended: the opening time and id of the last incident it returned."""

    opened_at: datetime
    incident_id: str

    def is_before(self, entry: OpenIncident) -> bool:
        """Whether ``entry`` comes after this position, most recently opened first and then by id."""
        if entry.opened_at != self.opened_at:
            return entry.opened_at < self.opened_at
        return entry.incident.id > self.incident_id


class _Sight:
    """What one caller sees during one call; asks the restricted check at most once, when first needed."""

    def __init__(self, may_read_restricted: RestrictedCheck, is_member: MemberCheck) -> None:
        self._check = may_read_restricted
        self._is_member = is_member
        self._restricted: bool | None = None

    async def restricted(self) -> bool:
        if self._restricted is None:
            self._restricted = await self._check()
        return self._restricted

    async def sees(self, incident: Incident) -> bool:
        if can_view(incident, IncidentViewer(may_read=True)):
            return True
        if can_view(incident, IncidentViewer(may_read=True, is_member=await self._is_member(incident))):
            return True
        return can_view(incident, IncidentViewer(may_read=True, may_read_restricted=await self.restricted()))


async def get_visible(
    incidents: IncidentStore, incident_id: str, may_read_restricted: RestrictedCheck, *, is_member: MemberCheck = _no_member
) -> OperationResult[Incident]:
    """Return the incident, or the one NOT_FOUND given for an unknown incident and for a hidden one.

    A record that cannot be read may be a security incident's, so only a caller who may read those
    learns it exists.
    """
    sight = _Sight(may_read_restricted, is_member)
    result = await incidents.get(incident_id)
    if result.data is not None:
        return result if await sight.sees(result.data) else no_such_incident()
    if result.error_code == ErrorCode.INCIDENT_RECORD_UNREADABLE and not await sight.restricted():
        return no_such_incident()
    return result


async def list_visible(
    incidents: IncidentStore,
    may_read_restricted: RestrictedCheck,
    sizes: PageSizes,
    *,
    page_size: int | None,
    page_token: str | None,
    is_member: MemberCheck = _no_member,
) -> OperationResult[IncidentPage]:
    """Return one page of the open incidents the caller may see, most recently opened first.

    Reads on past hidden incidents until the page is full and one more is known, or none is left, so a
    short page is always the last. A page size out of range or a token this listing did not issue is
    PERMANENT_ERROR with ``INVALID_REQUEST``.
    """
    size = sizes.default if page_size is None else page_size
    if not 1 <= size <= sizes.maximum:
        return _invalid(f"page_size is between 1 and {sizes.maximum}")
    after = None if page_token is None else _decode_token(page_token)
    if page_token is not None and after is None:
        return _invalid("page_token is not one this listing issued")

    sight = _Sight(may_read_restricted, is_member)
    seen: list[OpenIncident] = []
    opened_before = None if after is None else after.opened_at + _INSTANT
    while True:
        read = await incidents.list_open_page(opened_before=opened_before, limit=size + 1)
        if read.data is None:
            return OperationResult.error(
                read.status, message=read.message or "", error_code=read.error_code, retry_after=read.retry_after
            )
        for entry in read.data.entries:
            if (after is None or after.is_before(entry)) and await sight.sees(entry.incident):
                seen.append(entry)
        opened_before = read.data.opened_before
        if len(seen) > size or opened_before is None:
            break
    page = seen[:size]
    token = _encode_token(page[-1]) if len(seen) > size else None
    return OperationResult.success(data=IncidentPage(tuple(entry.incident for entry in page), token))


def _invalid(message: str) -> OperationResult[Any]:
    return OperationResult.permanent_error(message, ErrorCode.INVALID_REQUEST)


def _encode_token(last: OpenIncident) -> str:
    document = {"v": _TOKEN_VERSION, "opened_at": last.opened_at.isoformat(), "id": last.incident.id}
    return base64.urlsafe_b64encode(json.dumps(document).encode()).rstrip(b"=").decode()


def _decode_token(token: str) -> _Position | None:
    """The position a token pages after, or ``None`` when this version of the listing did not issue it."""
    try:
        document = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))
        if not isinstance(document, dict) or document.get("v") != _TOKEN_VERSION or not isinstance(document.get("id"), str):
            return None
        opened_at = datetime.fromisoformat(document["opened_at"])
        if opened_at.utcoffset() is None:
            return None
        # The next read starts one instant later, so that must be a time too.
        _ = opened_at.astimezone(UTC) + _INSTANT
    except binascii.Error, KeyError, OverflowError, RecursionError, TypeError, ValueError:
        return None
    return _Position(opened_at=opened_at.astimezone(UTC), incident_id=document["id"])
