"""In-memory directory for tests and local runs, with the real source's observable rules.

It answers from seeded users, groups and members: emails (a user's manager email included), aliases and group keys
are compared and returned stripped and lowercased, a member-type filter is uppercased and an empty one refused
(``DIRECTORY_MEMBER_TYPES_INVALID``), as the Google adapter does; a group is found by its email or any alias (as Google's group key is), an unknown user or
group is ``NOT_FOUND``, ``get_user_groups`` lists direct groups only and
``check_membership`` follows nested groups, as Google's inverse lookup and ``hasMember`` do. A
bare query matches an email prefix, as the Google adapter's ``email:<query>*``. A scripted
result per method name (or a function of the call's arguments) replaces the seeded answer, and every call is recorded.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from capabilities.directory.api import (
    DirectoryGroup,
    DirectoryGroupsWithMembers,
    DirectoryGroupWithMembers,
    DirectoryMember,
    DirectoryProvider,
    DirectoryUser,
    MembershipCheckResult,
)
from contracts.operations import OperationResult, OperationStatus

type Scripted = OperationResult[Any] | Callable[..., OperationResult[Any] | None]
"""A method's scripted answer: a result, or a function of the call's arguments returning one (``None`` for the seeded answer)."""

USER = "USER"
GROUP = "GROUP"


def _email(value: str) -> str:
    """An email-form identifier as the contract returns it: stripped and lowercased."""
    return value.strip().lower()


def _normalised_group(group: DirectoryGroup, email: str) -> DirectoryGroup:
    """The group with its email and aliases normalised, aliases deduplicated and never repeating the email."""
    aliases = tuple(dict.fromkeys(alias for alias in map(_email, group.aliases) if alias and alias != email))
    return replace(group, group_email=email, aliases=aliases)


class InMemoryDirectoryProvider(DirectoryProvider):
    """``DirectoryProvider`` over seeded users, groups and members, or scripted results, recording each call."""

    def __init__(
        self,
        users: Iterable[DirectoryUser] = (),
        groups: Iterable[DirectoryGroup] = (),
        members: Mapping[str, Sequence[DirectoryMember]] | None = None,
        *,
        results: Mapping[str, Scripted] | None = None,
    ) -> None:
        self._users = {
            (email := _email(user.email)): replace(
                user, email=email, manager_email=_email(user.manager_email) if user.manager_email else None
            )
            for user in users
        }
        self._groups = {(email := _email(group.group_email)): _normalised_group(group, email) for group in groups}
        self._aliases = {alias: email for email, group in self._groups.items() for alias in group.aliases}
        self._aliases |= {group.provider_group_id: email for email, group in self._groups.items() if group.provider_group_id}
        self._members: dict[str, list[DirectoryMember]] = {}
        for group_key, listed in (members or {}).items():
            self._members.setdefault(self._key(group_key), []).extend(
                replace(member, email=_email(member.email)) for member in listed
            )
        self._results = dict(results or {})
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def _scripted(self, method: str, *args: Any) -> OperationResult[Any] | None:
        self.calls.append((method, args))
        scripted = self._results.get(method)
        return scripted(*args) if callable(scripted) else scripted

    def _key(self, group_key: str) -> str:
        """The group's primary email for its email, any alias or its provider group id; the lowercased key when no group has it."""
        if group_key.strip() in self._aliases:
            return self._aliases[group_key.strip()]
        key = _email(group_key)
        return self._aliases.get(key, key)

    @staticmethod
    def _not_found(kind: str, key: str) -> OperationResult[Any]:
        return OperationResult.error(OperationStatus.NOT_FOUND, message=f"{kind} not found: {key}")

    @staticmethod
    def _matches(email: str, query: str) -> bool:
        return not query or email.startswith(_email(query))

    @staticmethod
    def _member_types(include_member_types: set[str] | None) -> OperationResult[set[str] | None]:
        """The filter stripped and uppercased; an empty one is refused, as the Google adapter refuses it."""
        if include_member_types is None:
            return OperationResult.success(data=None)
        allowed = {str(kind).strip().upper() for kind in include_member_types if str(kind).strip()}
        if not allowed:
            return OperationResult.permanent_error(
                message="include_member_types must contain at least one type",
                error_code="DIRECTORY_MEMBER_TYPES_INVALID",
            )
        return OperationResult.success(data=allowed)

    def _typed(self, group_key: str, allowed: set[str] | None) -> list[DirectoryMember]:
        """The group's direct members; a member of another type than the allowed ones is left out, an untyped one kept."""
        listed = self._members.get(self._key(group_key), [])
        if allowed is None:
            return list(listed)
        return [member for member in listed if not member.member_type or member.member_type.upper() in allowed]

    def _contains(self, group_key: str, user_email: str, seen: set[str]) -> bool:
        if group_key in seen:
            return False
        seen.add(group_key)
        for member in self._members.get(group_key, []):
            if member.email == user_email and (member.member_type or USER).upper() == USER:
                return True
            if (member.member_type or "").upper() == GROUP and self._contains(self._key(member.email), user_email, seen):
                return True
        return False

    def warmup(self) -> OperationResult[None]:
        """Succeed, unless a result is scripted."""
        return self._scripted("warmup") or OperationResult.success()

    def health_check(self) -> OperationResult[None]:
        """Succeed, unless a result is scripted."""
        return self._scripted("health_check") or OperationResult.success()

    def get_user(self, email: str) -> OperationResult[DirectoryUser]:
        """The seeded user with that email, in any casing; NOT_FOUND otherwise."""
        if (scripted := self._scripted("get_user", email)) is not None:
            return scripted
        user = self._users.get(_email(email))
        return OperationResult.success(data=user) if user else self._not_found("user", email)

    def list_users(self, query: str = "", limit: int | None = None) -> OperationResult[list[DirectoryUser]]:
        """Seeded users whose email starts with the query, in seeding order, up to the limit."""
        if (scripted := self._scripted("list_users", query, limit)) is not None:
            return scripted
        users = [user for email, user in self._users.items() if self._matches(email, query)]
        return OperationResult.success(data=users[:limit])

    def get_group_members(
        self,
        group_key: str,
        include_member_types: set[str] | None = None,
    ) -> OperationResult[list[DirectoryMember]]:
        """The group's direct members of the requested types; NOT_FOUND for an unknown group."""
        if (scripted := self._scripted("get_group_members", group_key, include_member_types)) is not None:
            return scripted
        allowed = self._member_types(include_member_types)
        if not allowed.is_success:
            return allowed  # type: ignore[return-value]
        key = self._key(group_key)
        if key not in self._groups:
            return self._not_found("group", group_key)
        return OperationResult.success(data=self._typed(key, allowed.data))

    def get_group(self, group_key: str) -> OperationResult[DirectoryGroup]:
        """The seeded group with that email; NOT_FOUND otherwise."""
        if (scripted := self._scripted("get_group", group_key)) is not None:
            return scripted
        group = self._groups.get(self._key(group_key))
        return OperationResult.success(data=group) if group else self._not_found("group", group_key)

    def add_group_member(self, group_key: str, user_email: str, role: str = "MEMBER") -> OperationResult[DirectoryMember]:
        """Add the user to the group, visible to later reads; NOT_FOUND for an unknown group."""
        if (scripted := self._scripted("add_group_member", group_key, user_email, role)) is not None:
            return scripted
        key = self._key(group_key)
        if key not in self._groups:
            return self._not_found("group", group_key)
        member = DirectoryMember(email=_email(user_email), member_type=USER, role=role)
        self._members.setdefault(key, []).append(member)
        return OperationResult.success(data=member)

    def remove_group_member(self, group_key: str, user_email: str) -> OperationResult[None]:
        """Remove the user from the group; NOT_FOUND for an unknown group."""
        if (scripted := self._scripted("remove_group_member", group_key, user_email)) is not None:
            return scripted
        key = self._key(group_key)
        if key not in self._groups:
            return self._not_found("group", group_key)
        email = _email(user_email)
        self._members[key] = [member for member in self._members.get(key, []) if member.email != email]
        return OperationResult.success()

    def check_membership(self, group_key: str, user_email: str) -> OperationResult[MembershipCheckResult]:
        """Whether the user is in the group directly or through nested groups; NOT_FOUND for an unknown group."""
        if (scripted := self._scripted("check_membership", group_key, user_email)) is not None:
            return scripted
        group = self._groups.get(self._key(group_key))
        if group is None:
            return self._not_found("group", group_key)
        email = _email(user_email)
        return OperationResult.success(
            data=MembershipCheckResult(
                group_email=group.group_email,
                group_slug=group.group_slug,
                provider_group_id=group.provider_group_id,
                user_email=email,
                is_member=self._contains(group.group_email, email, set()),
            )
        )

    def list_groups(self, query: str = "", limit: int | None = None) -> OperationResult[list[DirectoryGroup]]:
        """Seeded groups whose email starts with the query, in seeding order, up to the limit."""
        if (scripted := self._scripted("list_groups", query, limit)) is not None:
            return scripted
        groups = [group for email, group in self._groups.items() if self._matches(email, query)]
        return OperationResult.success(data=groups[:limit])

    def list_groups_with_members(
        self,
        query: str = "",
        limit: int | None = None,
        include_member_types: set[str] | None = None,
    ) -> OperationResult[DirectoryGroupsWithMembers]:
        """Each matching group with its direct members of the requested types; empty groups included."""
        if (scripted := self._scripted("list_groups_with_members", query, limit, include_member_types)) is not None:
            return scripted
        allowed = self._member_types(include_member_types)
        if not allowed.is_success:
            return allowed  # type: ignore[return-value]
        groups = [group for email, group in self._groups.items() if self._matches(email, query)][:limit]
        paired = tuple(
            DirectoryGroupWithMembers(group=group, members=tuple(self._typed(group.group_email, allowed.data)))
            for group in groups
        )
        return OperationResult.success(data=DirectoryGroupsWithMembers(groups=paired))

    def get_user_groups(self, user_email: str) -> OperationResult[list[DirectoryGroup]]:
        """The groups listing the user as a direct member; nested groups are not expanded."""
        if (scripted := self._scripted("get_user_groups", user_email)) is not None:
            return scripted
        email = _email(user_email)
        return OperationResult.success(
            data=[
                group
                for key, group in self._groups.items()
                if any(member.email == email for member in self._members.get(key, []))
            ]
        )

    def get_group_members_batch(
        self,
        group_keys: list[str],
        include_member_types: set[str] | None = None,
    ) -> OperationResult[dict[str, list[DirectoryMember]]]:
        """Every requested key mapped to its direct members; an unknown or empty group maps to an empty list."""
        if (scripted := self._scripted("get_group_members_batch", group_keys, include_member_types)) is not None:
            return scripted
        allowed = self._member_types(include_member_types)
        if not allowed.is_success:
            return allowed  # type: ignore[return-value]
        return OperationResult.success(data={_email(key): self._typed(key, allowed.data) for key in group_keys})
