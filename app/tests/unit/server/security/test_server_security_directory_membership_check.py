"""The Directory group membership answers from the IdP-asserted email, an active identity and hasMember by group id.

A fake directory provider stands in for Google: it holds the users (active or
suspended), the (group id, email) memberships and the failures to raise, and
records every call. Each case asserts the membership answer and which calls were
made, since the adapter must stop at the first yes and never ask a group for an
identity that is unknown, suspended or has no email.
"""

import pytest

from contracts.operations import OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference
from contracts.security.membership import GroupReference, IdentityProviderKind
from infrastructure.directory.models import DirectoryUser, MembershipCheckResult
from server.security.directory_membership import DirectoryGroupMembership, TenantMismatchError, directory_membership_for
from server.security.settings import GroupEntry, RoleEntry

pytestmark = pytest.mark.unit

DOMAIN = "example.invalid"
EMAIL = f"person@{DOMAIN}"
PERSON = ActorReference(ActorKind.USER, "https://idp.test.invalid", "user:default/person", EMAIL)
NO_EMAIL = ActorReference(ActorKind.USER, "https://idp.test.invalid", "user:default/nobody")
FIRST = GroupReference(IdentityProviderKind.GOOGLE, DOMAIN, "group-first", "First")
SECOND = GroupReference(IdentityProviderKind.GOOGLE, DOMAIN, "group-second", "Second")


class FakeDirectory:
    """Answers get_user and check_membership from its tables; records each call."""

    def __init__(
        self,
        *,
        active: bool | None = True,
        known: bool = True,
        members: frozenset[str] = frozenset(),
        missing_groups: frozenset[str] = frozenset(),
        user_failure: OperationStatus | None = None,
        group_failure: OperationStatus | None = None,
        raises: bool = False,
    ) -> None:
        self.active = active
        self.known = known
        self.members = members
        self.missing_groups = missing_groups
        self.user_failure = user_failure
        self.group_failure = group_failure
        self.raises = raises
        self.calls: list[tuple[str, str]] = []

    def get_user(self, email: str) -> OperationResult[DirectoryUser]:
        self.calls.append(("get_user", email))
        if self.user_failure is not None:
            return OperationResult.error(self.user_failure, "user read failed", "503")
        if not self.known:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such user", "404")
        return OperationResult.success(DirectoryUser(email=email, provider_user_id="u-1", is_active=self.active))

    def check_membership(self, group_key: str, user_email: str) -> OperationResult[MembershipCheckResult]:
        self.calls.append(("has_member", group_key))
        if self.raises:
            raise RuntimeError("unexpected directory answer")
        if self.group_failure is not None:
            return OperationResult.error(self.group_failure, "membership read failed", "503")
        if group_key in self.missing_groups:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such group", "404")
        member = group_key in self.members
        return OperationResult.success(MembershipCheckResult(group_key, group_key, None, user_email, member))


async def _ask(directory: FakeDirectory, actor: ActorReference = PERSON) -> OperationResult[bool]:
    return await DirectoryGroupMembership(directory).is_member(actor, [FIRST, SECOND])


async def test_the_first_group_holding_the_identity_answers_yes_and_stops() -> None:
    directory = FakeDirectory(members=frozenset({"group-first", "group-second"}))

    answer = await _ask(directory)

    assert answer.is_success and answer.data is True
    assert directory.calls == [("get_user", EMAIL), ("has_member", "group-first")]


async def test_no_group_holding_the_identity_answers_no_after_asking_each() -> None:
    directory = FakeDirectory(missing_groups=frozenset({"group-first"}))

    answer = await _ask(directory)

    assert answer.is_success and answer.data is False
    assert directory.calls == [("get_user", EMAIL), ("has_member", "group-first"), ("has_member", "group-second")]


async def test_a_caller_without_an_email_is_not_a_member_and_nothing_is_asked() -> None:
    directory = FakeDirectory(members=frozenset({"group-first"}))

    answer = await _ask(directory, NO_EMAIL)

    assert answer.is_success and answer.data is False
    assert directory.calls == []


@pytest.mark.parametrize("directory", [FakeDirectory(known=False), FakeDirectory(active=False)], ids=["unknown", "suspended"])
async def test_an_unknown_or_suspended_identity_is_not_a_member_and_no_group_is_asked(directory: FakeDirectory) -> None:
    directory.members = frozenset({"group-first"})

    answer = await _ask(directory)

    assert answer.is_success and answer.data is False
    assert directory.calls == [("get_user", EMAIL)]


async def test_an_identity_whose_active_status_is_unknown_answers_a_transient_error_and_no_group_is_asked() -> None:
    directory = FakeDirectory(active=None, members=frozenset({"group-first"}))

    answer = await _ask(directory)

    assert answer.status is OperationStatus.TRANSIENT_ERROR
    assert directory.calls == [("get_user", EMAIL)]


@pytest.mark.parametrize(
    "directory",
    [
        FakeDirectory(user_failure=OperationStatus.TRANSIENT_ERROR),
        FakeDirectory(group_failure=OperationStatus.TRANSIENT_ERROR),
        FakeDirectory(group_failure=OperationStatus.UNAUTHORIZED),
        FakeDirectory(raises=True),
    ],
    ids=["user-read", "group-read", "refused-credentials", "unexpected"],
)
async def test_an_unreadable_directory_answers_a_transient_error_never_a_grant(directory: FakeDirectory) -> None:
    answer = await _ask(directory)

    assert answer.status is OperationStatus.TRANSIENT_ERROR
    assert answer.data is None


def _role(*groups: GroupEntry) -> RoleEntry:
    return RoleEntry(permissions=("webhooks.admin",), groups=groups)


def _group(tenant: str = DOMAIN) -> GroupEntry:
    return GroupEntry(idp=IdentityProviderKind.GOOGLE, tenant=tenant, group_id="group-first", label="First")


def test_no_role_with_groups_builds_no_membership_and_reads_no_tenant() -> None:
    def no_tenant() -> str | None:
        raise AssertionError("the tenant is read only when a role lists groups")

    assert directory_membership_for({"bots": RoleEntry(permissions=("webhooks.admin",))}, no_tenant, FakeDirectory) is None


def test_groups_of_the_configured_tenant_build_the_directory_membership() -> None:
    membership = directory_membership_for({"admins": _role(_group())}, lambda: f"admin@{DOMAIN}", FakeDirectory)

    assert isinstance(membership, DirectoryGroupMembership)


@pytest.mark.parametrize(
    ("delegated_user", "tenant"),
    [(f"admin@{DOMAIN}", "other.invalid"), (None, DOMAIN)],
    ids=["other-tenant", "no-google-tenant"],
)
def test_a_group_the_configured_tenant_cannot_check_stops_boot_naming_the_role(delegated_user: str | None, tenant: str) -> None:
    with pytest.raises(TenantMismatchError, match="admins"):
        directory_membership_for({"admins": _role(_group(tenant))}, lambda: delegated_user, FakeDirectory)
