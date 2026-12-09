"""The host Authorizer denies by default and logs each decision once on the security audit logger.

The authorizer runs over hand-built permissions and roles, the in-memory group
membership fake and a fixed clock. Each case asserts the result's status and code
(what the problem map turns into 401, 403 or 503) and the single
authorization_decision event, whose fields must never carry the actor's email.
"""

from collections.abc import MutableMapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference, Permission, PermissionLevel
from contracts.security.membership import IdentityProviderKind
from server.security import authorizer as host
from server.security.authorizer import HostAuthorizer
from server.security.settings import GroupEntry, MachinePrincipalEntry, RoleEntry
from tests.fixtures.in_memory_group_membership import InMemoryGroupMembership

pytestmark = pytest.mark.unit

DECIDED_AT = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
PERSON = ActorReference(ActorKind.USER, "https://idp.test.invalid", "user:default/person", "person@example.invalid")
WORKLOAD = ActorReference(ActorKind.MACHINE, "https://ci.test.invalid", "repo:example/deploy")
GROUP = GroupEntry(idp=IdentityProviderKind.GOOGLE, tenant="C-test", group_id="g-operators", label="Operators")
OTHER_GROUP = GroupEntry(idp=IdentityProviderKind.GOOGLE, tenant="C-test", group_id="g-other", label="Other")
PERMISSIONS = {
    "rant.read": Permission("rant.read", PermissionLevel.EVERYONE),
    "incident.declare": Permission("incident.declare", PermissionLevel.AUTHENTICATED),
    "webhooks.admin": Permission("webhooks.admin", PermissionLevel.ROLE),
}
ROLES = {
    "other": RoleEntry(permissions=("webhooks.admin",), groups=(OTHER_GROUP,)),
    "operators": RoleEntry(
        permissions=("webhooks.admin", "incident.declare"),
        groups=(GROUP,),
        machine_principals=(MachinePrincipalEntry(issuer=WORKLOAD.issuer, subject=WORKLOAD.subject, label="Deploy"),),
    ),
}


def _authorizer(membership: InMemoryGroupMembership | None = None) -> HostAuthorizer:
    return HostAuthorizer(PERMISSIONS, ROLES, membership, clock=lambda: DECIDED_AT)


async def _decide(
    actor: ActorReference | None, permission_id: str, membership: InMemoryGroupMembership | None = None
) -> tuple[OperationResult[None], MutableMapping[str, Any]]:
    with capture_logs() as events:
        result = await _authorizer(membership).require(actor, permission_id)
    assert len(events) == 1
    return result, events[0]


def _member(group: GroupEntry = GROUP) -> InMemoryGroupMembership:
    return InMemoryGroupMembership([(group.reference(), PERSON)])


async def test_an_undeclared_permission_is_denied_even_to_a_role_holder() -> None:
    result, event = await _decide(PERSON, "webhooks.delete", _member())

    assert (result.status, result.error_code) == (OperationStatus.UNAUTHORIZED, ErrorCode.PERMISSION_DENIED)
    assert (event["outcome"], event["reason"], event["level"]) == ("denied", "undeclared", None)


async def test_an_everyone_permission_is_granted_without_a_caller() -> None:
    result, event = await _decide(None, "rant.read")

    assert result.is_success
    assert (event["outcome"], event["actor_kind"]) == ("granted", None)


async def test_a_caller_is_required_above_everyone() -> None:
    result, event = await _decide(None, "incident.declare")

    assert (result.status, result.error_code) == (OperationStatus.UNAUTHORIZED, ErrorCode.CREDENTIALS_MISSING)
    assert (event["outcome"], event["reason"]) == ("denied", "credentials_missing")


async def test_the_authenticated_level_grants_a_person() -> None:
    result, event = await _decide(PERSON, "incident.declare")

    assert result.is_success
    assert (event["outcome"], event["level"], event["role"]) == ("granted", "authenticated", None)


async def test_the_authenticated_level_alone_grants_a_workload_nothing_but_its_role_does() -> None:
    result, event = await _decide(WORKLOAD, "incident.declare")

    assert result.is_success
    assert event["role"] == "operators"


async def test_a_role_permission_is_granted_through_the_first_group_that_holds_the_person() -> None:
    membership = _member()
    result, event = await _decide(PERSON, "webhooks.admin", membership)

    assert result.is_success
    assert event["role"] == "operators"
    assert membership.asked == [OTHER_GROUP.reference(), GROUP.reference()]


async def test_a_role_permission_is_granted_to_a_listed_machine_principal() -> None:
    result, event = await _decide(WORKLOAD, "webhooks.admin")

    assert result.is_success
    assert (event["role"], event["actor_kind"]) == ("operators", "machine")


async def test_a_role_permission_is_denied_to_a_person_in_no_group() -> None:
    result, event = await _decide(PERSON, "webhooks.admin", InMemoryGroupMembership())

    assert result.error_code == ErrorCode.PERMISSION_DENIED
    assert (event["outcome"], event["reason"]) == ("denied", "not_granted")


async def test_without_a_membership_reader_no_group_grants_a_role() -> None:
    result, _ = await _decide(PERSON, "webhooks.admin", None)

    assert result.error_code == ErrorCode.PERMISSION_DENIED


async def test_an_unreadable_membership_is_unavailable_not_granted_and_alerts_per_role() -> None:
    with capture_logs() as events:
        result = await _authorizer(InMemoryGroupMembership(unreadable=True)).require(PERSON, "webhooks.admin")

    assert result.status is OperationStatus.TRANSIENT_ERROR
    alerts, (decision,) = events[:-1], events[-1:]
    assert [(alert["event"], alert["log_level"], alert["role"]) for alert in alerts] == [
        ("authorization_membership_unavailable", "error", "other"),
        ("authorization_membership_unavailable", "error", "operators"),
    ]
    assert (decision["outcome"], decision["reason"], decision["log_level"]) == (
        "unavailable",
        "membership_unavailable",
        "warning",
    )


async def test_a_decision_records_its_time_source_and_expiry_and_never_the_email() -> None:
    _, event = await _decide(PERSON, "webhooks.admin", InMemoryGroupMembership())

    assert event == {
        "event": "authorization_decision",
        "log_level": "info",
        "permission": "webhooks.admin",
        "outcome": "denied",
        "reason": "not_granted",
        "level": "role",
        "role": None,
        "actor_kind": "user",
        "actor_issuer": PERSON.issuer,
        "actor_subject": PERSON.subject,
        "decided_at": DECIDED_AT.isoformat(),
        "source": "checked",
        "expires_at": (DECIDED_AT + timedelta(seconds=60)).isoformat(),
    }
    assert "person@example.invalid" not in repr(event)


def test_decisions_go_to_the_security_audit_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    names: list[str] = []
    monkeypatch.setattr(host.structlog, "get_logger", lambda name: names.append(name))

    _authorizer()

    assert names == ["security_audit"]
