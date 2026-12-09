"""Group membership read from the Google Directory: an active identity, then hasMember by group id.

The identity checked is the IdP-asserted email (``ActorReference.display_email``),
tolerated until people are resolved (decisions/authorization.md). An actor without
one, an identity the Directory does not know or a suspended one is in no group;
an identity whose active status the Directory does not state is unreadable.
Otherwise the groups are asked in order and the first yes wins; hasMember counts
nested groups of the same domain. Any read that fails, or answers unexpectedly,
makes the whole answer a TRANSIENT_ERROR, so the authorizer refuses rather than
grants.

The Directory client is synchronous, so each call runs in a worker thread.
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

import structlog

from contracts.operations import OperationResult, OperationStatus
from contracts.security.actor import ActorReference
from contracts.security.membership import GroupMembership, GroupReference, IdentityProviderKind
from infrastructure.directory.models import DirectoryUser, MembershipCheckResult
from server.security.settings import RoleEntry

logger = structlog.get_logger()


class DirectoryReader(Protocol):
    """The two Directory reads the membership check needs."""

    def get_user(self, email: str) -> OperationResult[DirectoryUser]: ...

    def check_membership(self, group_key: str, user_email: str) -> OperationResult[MembershipCheckResult]: ...


class TenantMismatchError(RuntimeError):
    """A role lists a Google group the configured Google tenant cannot check; boot stops."""


class DirectoryGroupMembership:
    """GroupMembership over the Google Directory."""

    def __init__(self, directory: DirectoryReader) -> None:
        self._directory = directory

    async def is_member(self, actor: ActorReference, groups: Sequence[GroupReference]) -> OperationResult[bool]:
        """Return True at the first group holding the actor's active identity, False when none does."""
        email = actor.display_email
        if not email:
            return OperationResult.success(False)
        try:
            return await self._ask(email, groups)
        except Exception as exc:  # any unexpected Directory answer refuses, never grants
            logger.error("authorization_membership_read_failed", error_type=type(exc).__name__)
            return OperationResult.transient_error("Group membership read failed")

    async def _ask(self, email: str, groups: Sequence[GroupReference]) -> OperationResult[bool]:
        user = await asyncio.to_thread(self._directory.get_user, email)
        if user.status is OperationStatus.NOT_FOUND:
            return OperationResult.success(False)
        if not user.is_success or user.data is None:
            return _unreadable(user)
        if user.data.is_active is None:
            return OperationResult.transient_error("Group membership unreadable: identity has no active status")
        if not user.data.is_active:
            return OperationResult.success(False)
        for group in groups:
            answer = await asyncio.to_thread(self._directory.check_membership, group.group_id, email)
            if answer.status is OperationStatus.NOT_FOUND:
                continue
            if not answer.is_success or answer.data is None:
                return _unreadable(answer)
            if answer.data.is_member:
                return OperationResult.success(True)
        return OperationResult.success(False)


def _unreadable[T](result: OperationResult[T]) -> OperationResult[bool]:
    return OperationResult.transient_error(f"Group membership unreadable: {result.status.value}", retry_after=result.retry_after)


def directory_membership_for(
    roles: Mapping[str, RoleEntry],
    delegated_user: Callable[[], str | None],
    directory: Callable[[], DirectoryReader],
) -> GroupMembership | None:
    """Build the Directory membership when a role lists groups; None when none does.

    Every Google group must name the configured tenant by its primary domain, the
    domain of the tenant's delegated user; otherwise boot stops naming the role.
    """
    grouped = {name: role for name, role in roles.items() if role.groups}
    if not grouped:
        return None
    user = delegated_user()
    domain = user.rpartition("@")[2].lower() if user else None
    for name, role in grouped.items():
        for group in role.groups:
            if group.idp is IdentityProviderKind.GOOGLE and group.tenant.lower() != domain:
                raise TenantMismatchError(
                    f"role {name!r} lists a Google group outside the configured Google tenant"
                    if domain
                    else f"role {name!r} lists a Google group but no Google tenant with a delegated user is configured"
                )
    return DirectoryGroupMembership(directory())
