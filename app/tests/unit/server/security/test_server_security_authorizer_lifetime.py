"""The host Authorizer keeps a membership verdict for its lifetime and refuses or grants by rule when the IdP fails.

The authorizer runs over hand-built permissions and roles, the in-memory group
membership fake (made unreadable to stand for an IdP outage) and a clock the test
moves. Each case asserts what the membership was asked (reuse within a lifetime,
a re-check after it, always for a privileged permission), the result's status, and
the authorization_decision fields source and expires_at; outages also assert the
single ERROR alert per role per grace window.
"""

from collections.abc import MutableMapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.operations import OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference, Permission, PermissionAction, PermissionLevel
from contracts.security.membership import IdentityProviderKind
from server.security.authorizer import DecisionLifetime, HostAuthorizer
from server.security.settings import GroupEntry, RoleEntry
from tests.fixtures.in_memory_group_membership import InMemoryGroupMembership

pytestmark = pytest.mark.unit

START = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
LIFETIME = DecisionLifetime(granted_seconds=900, denied_seconds=60, grace_seconds=900, max_entries=2)
PERSON = ActorReference(ActorKind.USER, "https://idp.test.invalid", "user:default/person", "person@example.invalid")
OTHER = ActorReference(ActorKind.USER, "https://idp.test.invalid", "user:default/other", "other@example.invalid")
THIRD = ActorReference(ActorKind.USER, "https://idp.test.invalid", "user:default/third", "third@example.invalid")
ADMINS = GroupEntry(idp=IdentityProviderKind.GOOGLE, tenant="example.invalid", group_id="group-admins", label="Admins")
READERS = GroupEntry(idp=IdentityProviderKind.GOOGLE, tenant="example.invalid", group_id="group-readers", label="Readers")
PERMISSIONS = {
    "webhooks.admin": Permission("webhooks.admin", PermissionLevel.ROLE),
    "webhooks.read": Permission("webhooks.read", PermissionLevel.ROLE, PermissionAction.READ),
    "webhooks.rotate": Permission("webhooks.rotate", PermissionLevel.ROLE, PermissionAction.READ, privileged=True),
}
ROLES = {
    "readers": RoleEntry(permissions=("webhooks.read",), groups=(READERS,)),
    "admins": RoleEntry(permissions=("webhooks.admin", "webhooks.read", "webhooks.rotate"), groups=(ADMINS,)),
}


class Clock:
    """A clock the test moves forward."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


def _setup(*members: ActorReference) -> tuple[HostAuthorizer, InMemoryGroupMembership, Clock]:
    membership = InMemoryGroupMembership([(ADMINS.reference(), member) for member in members])
    clock = Clock()
    return HostAuthorizer(PERMISSIONS, ROLES, membership, clock=clock, lifetime=LIFETIME), membership, clock


async def _decide(
    authorizer: HostAuthorizer, permission_id: str, actor: ActorReference = PERSON
) -> tuple[OperationResult[None], list[MutableMapping[str, Any]]]:
    with capture_logs() as events:
        result = await authorizer.require(actor, permission_id)
    return result, events


def _decision(events: list[MutableMapping[str, Any]]) -> MutableMapping[str, Any]:
    (decision,) = [event for event in events if event["event"] == "authorization_decision"]
    return decision


def _alerts(events: list[MutableMapping[str, Any]]) -> list[MutableMapping[str, Any]]:
    return [event for event in events if event["event"] == "authorization_membership_unavailable"]


async def test_a_yes_is_reused_within_its_lifetime_and_checked_again_after_it() -> None:
    authorizer, membership, clock = _setup(PERSON)
    await _decide(authorizer, "webhooks.admin")
    membership.asked.clear()

    clock.advance(899)
    result, events = await _decide(authorizer, "webhooks.admin")
    assert result.is_success and membership.asked == []
    assert (_decision(events)["source"], _decision(events)["expires_at"]) == ("cached", "2026-12-09T12:15:00+00:00")

    clock.advance(1)
    result, events = await _decide(authorizer, "webhooks.admin")
    assert result.is_success and membership.asked == [ADMINS.reference()]
    assert (_decision(events)["source"], _decision(events)["expires_at"]) == ("checked", "2026-12-09T12:30:00+00:00")


async def test_a_no_is_reused_only_for_the_denied_lifetime() -> None:
    authorizer, membership, clock = _setup()
    await _decide(authorizer, "webhooks.admin")
    membership.asked.clear()

    clock.advance(59)
    result, _ = await _decide(authorizer, "webhooks.admin")
    assert result.error_code == "PERMISSION_DENIED" and membership.asked == []

    clock.advance(1)
    await _decide(authorizer, "webhooks.admin")
    assert membership.asked == [ADMINS.reference()]


async def test_a_no_is_audited_with_its_source_and_the_denied_expiry() -> None:
    authorizer, _, clock = _setup()

    _, events = await _decide(authorizer, "webhooks.read")
    assert (_decision(events)["outcome"], _decision(events)["source"]) == ("denied", "checked")
    assert _decision(events)["expires_at"] == "2026-12-09T12:01:00+00:00"

    clock.advance(30)
    _, events = await _decide(authorizer, "webhooks.read")
    assert (_decision(events)["source"], _decision(events)["expires_at"]) == ("cached", "2026-12-09T12:01:00+00:00")


async def test_only_the_groups_of_a_role_granting_the_permission_are_asked() -> None:
    authorizer, membership, _ = _setup(PERSON)

    result, _ = await _decide(authorizer, "webhooks.admin")

    assert result.is_success
    assert membership.asked == [ADMINS.reference()]


async def test_a_privileged_permission_always_checks_with_the_idp() -> None:
    authorizer, membership, clock = _setup(PERSON)
    await _decide(authorizer, "webhooks.admin")
    membership.asked.clear()

    clock.advance(10)
    result, events = await _decide(authorizer, "webhooks.rotate")

    assert result.is_success and membership.asked == [ADMINS.reference()]
    assert _decision(events)["source"] == "checked"


async def test_an_outage_refuses_a_write_once_its_verdict_lapsed_and_alerts() -> None:
    authorizer, membership, clock = _setup(PERSON)
    await _decide(authorizer, "webhooks.admin")
    membership.unreadable = True

    clock.advance(900)
    result, events = await _decide(authorizer, "webhooks.admin")

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert _decision(events)["outcome"] == "unavailable"
    assert [(alert["log_level"], alert["role"]) for alert in _alerts(events)] == [("error", "admins")]


async def test_an_outage_refuses_a_privileged_read_even_within_its_lifetime() -> None:
    authorizer, membership, _ = _setup(PERSON)
    await _decide(authorizer, "webhooks.read")
    membership.unreadable = True

    result, _ = await _decide(authorizer, "webhooks.rotate")

    assert result.status is OperationStatus.TRANSIENT_ERROR


async def test_an_outage_keeps_a_read_granted_within_the_grace_then_refuses_it() -> None:
    authorizer, membership, clock = _setup(PERSON)
    await _decide(authorizer, "webhooks.read")
    membership.unreadable = True

    clock.advance(900 + 899)
    result, events = await _decide(authorizer, "webhooks.read")
    assert result.is_success
    assert (_decision(events)["source"], _decision(events)["expires_at"]) == ("grace", "2026-12-09T12:30:00+00:00")
    assert [alert["role"] for alert in _alerts(events)] == ["readers", "admins"]

    clock.advance(1)
    result, events = await _decide(authorizer, "webhooks.read")
    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert _alerts(events) == []


async def test_an_outage_alerts_once_per_role_within_a_grace_window() -> None:
    authorizer, membership, clock = _setup(PERSON, OTHER)
    await _decide(authorizer, "webhooks.admin")
    membership.unreadable = True
    clock.advance(900)

    _, first = await _decide(authorizer, "webhooks.admin")
    _, second = await _decide(authorizer, "webhooks.admin", OTHER)
    clock.advance(900)
    _, third = await _decide(authorizer, "webhooks.admin")

    assert [len(_alerts(events)) for events in (first, second, third)] == [1, 0, 1]


async def test_an_outage_never_turns_a_cached_no_into_a_grant() -> None:
    authorizer, membership, clock = _setup()
    await _decide(authorizer, "webhooks.read")
    membership.unreadable = True

    clock.advance(60)
    result, _ = await _decide(authorizer, "webhooks.read")

    assert result.status is OperationStatus.TRANSIENT_ERROR


async def test_the_cache_holds_at_most_its_bound_and_forgets_the_oldest_first() -> None:
    authorizer, membership, _ = _setup(PERSON, OTHER, THIRD)
    for actor in (PERSON, OTHER, THIRD):
        await _decide(authorizer, "webhooks.admin", actor)
    membership.asked.clear()

    await _decide(authorizer, "webhooks.admin", THIRD)
    assert membership.asked == []
    await _decide(authorizer, "webhooks.admin", PERSON)
    assert membership.asked == [ADMINS.reference()]
