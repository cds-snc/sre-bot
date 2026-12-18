"""The read service answers only what its caller may see (decisions/incident-coordination.md).

``InMemoryIncidentStore`` holds the records, and the restricted check is a counter that answers a
fixed verdict. Assertions cover that a hidden incident and an unknown one give the identical result,
that the restricted check is asked at most once and only when a security incident was read, and that
neither a page's length nor its token tells that an incident was left out.
"""

import base64
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.api import Incident
from features.incident.response.service.read import IncidentPage, PageSizes, get_visible, list_visible
from tests.factories.incident import declared_incident, incident_store_with

pytestmark = pytest.mark.unit

NOON = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SIZES = PageSizes(default=2, maximum=5)


class RestrictedCheck:
    """Answers whether the caller may read security incidents, counting how often it is asked."""

    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed
        self.asked = 0

    async def __call__(self) -> bool:
        self.asked += 1
        return self.allowed


def _incident(incident_id: str, *, hours: int = 0, security: bool = False) -> Incident:
    return replace(declared_incident(incident_id, security_incident=security), declared_at=NOON + timedelta(hours=hours))


class UnreadableStore(InMemoryIncidentStore):
    """Holds one record that cannot be read, whatever its id."""

    async def get(self, incident_id: str) -> OperationResult[Incident]:
        return OperationResult.permanent_error("cannot read", ErrorCode.INCIDENT_RECORD_UNREADABLE)


async def _list(
    store: InMemoryIncidentStore, check: RestrictedCheck, *, size: int | None = None, token: str | None = None
) -> IncidentPage:
    result = await list_visible(store, check, SIZES, page_size=size, page_token=token)
    assert result.data is not None, result
    return result.data


async def _all_pages(store: InMemoryIncidentStore, check: RestrictedCheck, *, size: int) -> list[list[str]]:
    pages: list[list[str]] = []
    token: str | None = None
    for _ in range(20):
        page = await _list(store, check, size=size, token=token)
        pages.append([incident.id for incident in page.incidents])
        token = page.next_page_token
        if token is None:
            return pages
    raise AssertionError("the listing never ended")


async def test_an_ordinary_incident_is_read_without_the_restricted_check() -> None:
    check = RestrictedCheck(True)

    result = await get_visible(incident_store_with(_incident("i-1")), "i-1", check)

    assert result.data is not None and result.data.id == "i-1"
    assert check.asked == 0


async def test_a_security_incident_is_read_once_the_restricted_check_allows_it() -> None:
    check = RestrictedCheck(True)

    result = await get_visible(incident_store_with(_incident("i-1", security=True)), "i-1", check)

    assert result.data is not None and result.data.id == "i-1"
    assert check.asked == 1


async def test_a_hidden_incident_and_an_unreadable_one_answer_exactly_as_an_unknown_one() -> None:
    unknown = await get_visible(incident_store_with(), "i-1", RestrictedCheck(False))
    hidden = await get_visible(incident_store_with(_incident("i-1", security=True)), "i-1", RestrictedCheck(False))
    unreadable = await get_visible(UnreadableStore(), "i-1", RestrictedCheck(False))

    assert unknown.status is OperationStatus.NOT_FOUND
    assert hidden == unknown
    assert unreadable == unknown


async def test_a_caller_allowed_to_read_security_incidents_is_told_a_record_is_unreadable() -> None:
    result = await get_visible(UnreadableStore(), "i-1", RestrictedCheck(True))

    assert result.error_code == ErrorCode.INCIDENT_RECORD_UNREADABLE


async def test_pages_are_full_and_hold_every_visible_incident_once() -> None:
    store = incident_store_with(
        _incident("e", hours=5),
        _incident("hidden-1", hours=4, security=True),
        _incident("hidden-2", hours=3, security=True),
        _incident("d", hours=2),
        _incident("c", hours=2),
        _incident("b", hours=1),
    )

    assert await _all_pages(store, RestrictedCheck(False), size=2) == [["e", "c"], ["d", "b"]]


async def test_the_token_names_the_last_incident_returned_never_a_hidden_one() -> None:
    store = incident_store_with(
        _incident("shown", hours=3), _incident("hidden", hours=2, security=True), _incident("next", hours=1)
    )

    page = await _list(store, RestrictedCheck(False), size=1)

    token = page.next_page_token
    assert token is not None
    document = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))
    assert document["id"] == "shown"


async def test_no_next_page_is_offered_when_only_hidden_incidents_are_left() -> None:
    store = incident_store_with(_incident("shown", hours=3), _incident("hidden", hours=2, security=True))

    page = await _list(store, RestrictedCheck(False), size=1)

    assert page.next_page_token is None


@pytest.mark.parametrize("allowed", [True, False])
async def test_the_restricted_check_is_asked_once_for_a_whole_listing(allowed: bool) -> None:
    store = incident_store_with(*(_incident(f"s-{n}", hours=n, security=True) for n in range(5)))
    check = RestrictedCheck(allowed)

    page = await _list(store, check, size=5)

    assert len(page.incidents) == (5 if allowed else 0)
    assert check.asked == 1


async def test_a_listing_of_ordinary_incidents_never_asks_the_restricted_check() -> None:
    check = RestrictedCheck(True)

    assert len((await _list(incident_store_with(_incident("i-1")), check)).incidents) == 1
    assert check.asked == 0


async def test_the_default_page_size_applies_when_none_is_asked() -> None:
    store = incident_store_with(*(_incident(f"i-{n}", hours=n) for n in range(4)))

    assert len((await _list(store, RestrictedCheck(False))).incidents) == SIZES.default


@pytest.mark.parametrize("size", [0, -1, SIZES.maximum + 1])
async def test_a_page_size_out_of_range_is_refused(size: int) -> None:
    result = await list_visible(incident_store_with(), RestrictedCheck(False), SIZES, page_size=size, page_token=None)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_REQUEST)


def _token(document: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(document).encode()).rstrip(b"=").decode()


@pytest.mark.parametrize(
    "token",
    [
        "",
        "not a token",
        "é",
        _token(["v", 1]),
        _token({"v": 2, "opened_at": NOON.isoformat(), "id": "a"}),
        _token({"v": 1, "opened_at": "yesterday", "id": "a"}),
        _token({"v": 1, "opened_at": "2026-12-01T12:00:00", "id": "a"}),
        _token({"v": 1, "opened_at": datetime.max.replace(tzinfo=UTC).isoformat(), "id": "a"}),
        _token({"v": 1, "opened_at": "0001-01-01T00:00:00+14:00", "id": "a"}),
        _token({"v": 1, "opened_at": NOON.isoformat(), "id": 7}),
    ],
)
async def test_a_token_this_listing_did_not_issue_is_refused(token: str) -> None:
    result = await list_visible(incident_store_with(), RestrictedCheck(False), SIZES, page_size=1, page_token=token)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_REQUEST)


async def test_a_store_failure_is_relayed() -> None:
    class FailingStore(InMemoryIncidentStore):
        async def list_open_page(self, *, opened_before: datetime | None = None, limit: int) -> OperationResult[object]:  # type: ignore[override]
            return OperationResult.transient_error("down", "THROTTLED", retry_after=2)

    result = await list_visible(FailingStore(), RestrictedCheck(False), SIZES, page_size=1, page_token=None)

    assert (result.status, result.retry_after) == (OperationStatus.TRANSIENT_ERROR, 2)


class MemberCheck:
    """Answers whether the caller is a member of an incident, from a fixed set of ids, counting the incidents asked about."""

    def __init__(self, *incident_ids: str) -> None:
        self.incident_ids = set(incident_ids)
        self.asked: list[str] = []

    async def __call__(self, incident: Incident) -> bool:
        self.asked.append(incident.id)
        return incident.id in self.incident_ids


async def test_a_member_reads_their_security_incident_without_the_restricted_check() -> None:
    """Membership is asked first, and a member never needs incident.read_restricted."""
    check = RestrictedCheck(False)
    member = MemberCheck("i-1")

    result = await get_visible(incident_store_with(_incident("i-1", security=True)), "i-1", check, is_member=member)

    assert result.data is not None and result.data.id == "i-1"
    assert member.asked == ["i-1"]
    assert check.asked == 0


async def test_a_non_member_without_the_permission_gets_the_unknown_answer() -> None:
    """Not a member of this incident and no restricted permission: the same NOT_FOUND as an unknown id."""
    unknown = await get_visible(incident_store_with(), "i-1", RestrictedCheck(False), is_member=MemberCheck())

    hidden = await get_visible(
        incident_store_with(_incident("i-1", security=True)), "i-1", RestrictedCheck(False), is_member=MemberCheck("i-2")
    )

    assert hidden == unknown


async def test_membership_is_asked_only_for_security_incidents() -> None:
    """An ordinary incident is visible to every reader; no membership read is spent on it."""
    member = MemberCheck()

    await get_visible(incident_store_with(_incident("i-1")), "i-1", RestrictedCheck(False), is_member=member)

    assert member.asked == []


async def test_a_listing_shows_a_member_the_security_incidents_they_belong_to_only() -> None:
    """Each security incident is checked on its own: the member sees theirs, not another one."""
    store = incident_store_with(
        _incident("mine", hours=3, security=True), _incident("theirs", hours=2, security=True), _incident("open", hours=1)
    )

    page = (
        await list_visible(store, RestrictedCheck(False), SIZES, page_size=5, page_token=None, is_member=MemberCheck("mine"))
    ).data

    assert page is not None
    assert [incident.id for incident in page.incidents] == ["mine", "open"]
