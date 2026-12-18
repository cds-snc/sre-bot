"""Who is a member of an incident, and the incident's roster as person references.

Membership is what grants access to a security incident, and members are people
(decisions/incident-coordination.md, Members; decisions/people-and-accounts.md):

- a person is a member when one of their linked Slack accounts holds a role on the incident or
  declared it; the roles are read from the incident in hand on every check and never copied, so a
  role change, a link or an unlink takes effect on the next read. The role fields hold Slack user
  ids until they move to person ids, which then replace the account match;
- or when they were added by hand (the member store);
- an inactive person is no member, and a read that fails proves nothing: a check that cannot be
  made is a no;
- while ``[incident_response] members_enabled`` is off, no one is.

A caller is a person only when the entry point resolves them: a Slack caller through the account
their user id names in the configured Slack tenant. Any other caller is no person until the
entry point resolves its callers to people.

``change_members`` adds and removes members by hand from the incident's conversation. Only a holder
of a role in ``member_change_roles``, or the declarer when nobody holds one, may, and they must be a
person (``added_by`` stores their person id). Each pick resolves to a person; an unlinked pick
(bots, guests and Slack Connect users are never linked) or an inactive one is refused, a role
holder needs no row. Each change is one conditional write with its own audit record
(``incident.member.add`` and ``incident.member.remove``, decisions/observability.md). In a private
conversation the bot then invites who was added and removes who was taken off; a public one is open
to the workspace anyway. That follower never undoes a membership change: a refusal is reported.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import structlog

from capabilities.audit.api import AuditCaller, AuditEvent, AuditOutcome, AuditTarget, AuditTrail
from capabilities.people.api import Account, People, Person, PersonStatus, Platform
from contracts.operations import ErrorCode, OperationResult
from contracts.security import SLACK_ACTOR_ISSUER_PREFIX, ActorReference
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentConversation,
    IncidentMember,
    IncidentStore,
    MemberSource,
    MemberStore,
    check_incident_role,
    find_incident_for_conversation,
)
from features.incident.response.service.status import StageOutcome, StageResult

logger = structlog.get_logger()

ADD_ACTION = "incident.member.add"
REMOVE_ACTION = "incident.member.remove"
_MEMBER_TARGET = "incident_member"
_INCIDENT_TARGET = "incident"

DECLARER = "declared_by"
"""The roster key of who declared the incident, which counts like a role for membership."""


class HolderStatus(StrEnum):
    """What is known of the person behind a role holder's account."""

    LINKED = "linked"
    UNLINKED = "unlinked"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class RoleHolder:
    """A held role as a person reference: the person id only when the account is linked to one."""

    status: HolderStatus
    person_id: str | None


@dataclass(frozen=True)
class Membership:
    """One member of an incident: the roles they hold (role values and ``declared_by``) and whether they were added by hand."""

    person_id: str
    roles: tuple[str, ...]
    added: bool


@dataclass(frozen=True)
class Roster:
    """Every role key (the five roles and ``declared_by``) to its holder, ``None`` when unheld, and the members by person id."""

    roles: Mapping[str, RoleHolder | None]
    members: tuple[Membership, ...]


def role_accounts(incident: Incident) -> dict[str, str]:
    """The incident's held roles and its declarer, each to the Slack user id holding it, in role order."""
    held = {role.value: getattr(incident, role.value) for role in IncidentRole}
    held[DECLARER] = incident.declared_by
    return {key: user_id for key, user_id in held.items() if user_id}


async def caller_person(people: People, slack_tenant: str | None, actor: ActorReference) -> OperationResult[Person | None]:
    """The person the caller is, or ``None`` when they are no linked person.

    A Slack caller resolves through ``Account.slack`` in the configured tenant; any other caller
    resolves to nobody, with no read.
    """
    if not actor.issuer.startswith(SLACK_ACTOR_ISSUER_PREFIX) or not slack_tenant:
        # TODO(TASK-83.8): resolve an HTTP caller through the entry point's person link.
        return OperationResult.success(data=None)
    return await people.person_for(Account.slack(slack_tenant, actor.subject))


async def slack_accounts(people: People, slack_tenant: str | None, person_id: str) -> set[str] | None:
    """The person's linked Slack user ids in ``slack_tenant``; ``None`` when their links cannot be read."""
    links = await people.links(person_id)
    if links.data is None:
        return None
    return {
        link.target.account_id
        for link in links.data
        if isinstance(link.target, Account)
        and link.target.platform == Platform.SLACK.value
        and link.target.tenant == slack_tenant
    }


class IncidentMembers:
    """Answers membership and rosters from People, the member store and the incident in hand; every call reads fresh."""

    def __init__(self, people: People, store: MemberStore, *, slack_tenant: str | None, enabled: bool) -> None:
        self._people = people
        self._store = store
        self._tenant = slack_tenant
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        """Whether membership grants anything here."""
        return self._enabled

    async def caller(self, actor: ActorReference) -> OperationResult[Person | None]:
        """The person the caller is, or ``None`` when they are no linked person (``caller_person``)."""
        return await caller_person(self._people, self._tenant, actor)

    async def is_member(self, incident: Incident, person: Person | None) -> bool:
        """Whether ``person`` is a member of ``incident``; any read that fails counts as not proving it."""
        if not self._enabled or person is None or person.status is not PersonStatus.ACTIVE:
            return False
        if set(role_accounts(incident).values()) & await self._slack_ids(person.id):
            return True
        stored = await self._store.get(incident.id, person.id)
        return stored.is_success and stored.data is not None

    async def roster(self, incident: Incident) -> OperationResult[Roster]:
        """The incident's roles as person references and its members; a members read that fails fails the roster."""
        accounts = role_accounts(incident)
        holders = await self._holders(set(accounts.values()))
        roles: dict[str, RoleHolder | None] = {role.value: None for role in IncidentRole}
        roles[DECLARER] = None
        held_by: dict[str, list[str]] = {}
        for key, user_id in accounts.items():
            holder, person = holders[user_id]
            roles[key] = holder
            if person is not None and person.status is PersonStatus.ACTIVE:
                held_by.setdefault(person.id, []).append(key)
        added: set[str] = set()
        if self._enabled:
            stored = await self._store.list_for_incident(incident.id)
            if stored.data is None:
                return OperationResult.error(
                    stored.status, message=stored.message or "", error_code=stored.error_code, retry_after=stored.retry_after
                )
            added = {member.person_id for member in stored.data if await self._active(member.person_id)}
        members = tuple(
            Membership(person_id, tuple(held_by.get(person_id, ())), person_id in added)
            for person_id in sorted(set(held_by) | added)
        )
        return OperationResult.success(data=Roster(roles=roles, members=members if self._enabled else ()))

    async def _slack_ids(self, person_id: str) -> set[str]:
        return await slack_accounts(self._people, self._tenant, person_id) or set()

    async def _holders(self, user_ids: Iterable[str]) -> dict[str, tuple[RoleHolder, Person | None]]:
        holders: dict[str, tuple[RoleHolder, Person | None]] = {}
        for user_id in user_ids:
            if not self._tenant:
                holders[user_id] = (RoleHolder(HolderStatus.UNAVAILABLE, None), None)
                continue
            found = await self._people.person_for(Account.slack(self._tenant, user_id))
            if not found.is_success:
                holders[user_id] = (RoleHolder(HolderStatus.UNAVAILABLE, None), None)
            elif found.data is None:
                holders[user_id] = (RoleHolder(HolderStatus.UNLINKED, None), None)
            else:
                holders[user_id] = (RoleHolder(HolderStatus.LINKED, found.data.id), found.data)
        return holders

    async def _active(self, person_id: str) -> bool:
        """Whether a stored member is an active person; a read that fails keeps them listed, since the roster grants nothing."""
        found = await self._people.get_person(person_id)
        if not found.is_success:
            return True
        return found.data is not None and found.data.status is PersonStatus.ACTIVE


@dataclass(frozen=True)
class MemberPolicy:
    """The [incident_response] member settings and the Slack tenant accounts are named in."""

    enabled: bool
    slack_tenant: str | None
    change_roles: tuple[IncidentRole, ...]
    max_added: int


@dataclass(frozen=True)
class MemberChangeRequest:
    """Who asked, in which conversation and when, to add and remove which Slack accounts."""

    conversation: ConversationReference
    by: str
    add: tuple[str, ...]
    remove: tuple[str, ...]
    at: datetime


class PickOutcome(StrEnum):
    """What happened to one picked account."""

    ADDED = "added"
    ALREADY = "already"
    HOLDS_ROLE = "holds_role"
    REMOVED = "removed"
    REMOVED_KEEPS_ROLE = "removed_keeps_role"
    UNLINKED = "unlinked"
    INACTIVE = "inactive"
    LIMIT = "limit"
    FAILED = "failed"


@dataclass(frozen=True)
class PickResult:
    """One picked Slack account and what happened to it."""

    user_id: str
    outcome: PickOutcome


@dataclass(frozen=True)
class MembersChange:
    """A change that was allowed: the incident, each pick's outcome in request order, and the conversation follower."""

    incident: Incident
    picks: tuple[PickResult, ...]
    conversation: StageResult


async def change_members(
    caller: AuditCaller,
    request: MemberChangeRequest,
    *,
    incidents: IncidentStore,
    people: People,
    store: MemberStore,
    conversations: IncidentConversation,
    audit: AuditTrail,
    policy: MemberPolicy,
) -> OperationResult[MembersChange]:
    """Add and remove the conversation's incident members, then bring a private conversation in line.

    Returns:
        The change; ``FEATURE_DISABLED`` while members are off; the conversation lookup's refusal;
        ``INCIDENT_ROLE_REQUIRED`` or ``PERSON_NOT_LINKED`` for a submitter who may not change
        members, with one refused audit record and nothing written.
    """
    if not policy.enabled:
        return OperationResult.permanent_error("Incident members are not switched on", ErrorCode.FEATURE_DISABLED)
    found = await find_incident_for_conversation(incidents, request.conversation)
    if not found.is_success or found.data is None:
        return OperationResult.error(
            found.status, message=found.message or "", error_code=found.error_code, retry_after=found.retry_after
        )
    incident = found.data
    log = logger.bind(operation="incident_members_change", incident_id=incident.id, user_id=request.by)
    action = ADD_ACTION if request.add else REMOVE_ACTION
    whole = AuditTarget(_INCIDENT_TARGET, incident.id)

    allowed = check_incident_role(incident, request.by, policy.change_roles)
    if not allowed.is_success:
        await _record(audit, caller, action, whole, request.at, ErrorCode.INCIDENT_ROLE_REQUIRED, log)
        return OperationResult.permanent_error("A member change role is required", ErrorCode.INCIDENT_ROLE_REQUIRED)
    changer = await caller_person(people, policy.slack_tenant, caller.actor)
    if changer.data is None or changer.data.status is not PersonStatus.ACTIVE:
        await _record(audit, caller, action, whole, request.at, ErrorCode.PERSON_NOT_LINKED, log)
        return OperationResult.permanent_error("The submitter is no linked person", ErrorCode.PERSON_NOT_LINKED)

    change = _Change(incident, request, people, store, audit, caller, policy, changer.data.id, log)
    picks = [*await change.additions(), *await change.removals()]
    follower = await _follow(conversations, incident, change.invited, change.removed, log, unread=change.unread)
    return OperationResult.success(MembersChange(incident=incident, picks=tuple(picks), conversation=follower))


class _Change:
    """One submission's writes, each audited, and the accounts the conversation follower acts on."""

    def __init__(
        self,
        incident: Incident,
        request: MemberChangeRequest,
        people: People,
        store: MemberStore,
        audit: AuditTrail,
        caller: AuditCaller,
        policy: MemberPolicy,
        changer_id: str,
        log: structlog.stdlib.BoundLogger,
    ) -> None:
        self._incident = incident
        self._request = request
        self._people = people
        self._store = store
        self._audit = audit
        self._caller = caller
        self._policy = policy
        self._changer = changer_id
        self._log = log
        self._roles = set(role_accounts(incident).values())
        self.invited: list[str] = []
        self.removed: list[str] = []
        self.unread: OperationResult[None] | None = None

    async def additions(self) -> list[PickResult]:
        results: list[PickResult] = []
        # members_max_added bounds what one submission sees, not a reserved count: each change is one
        # conditional write with no shared counter, so editors submitting at once may each add up to the
        # bound. The overshoot is limited by the modal's max_selected_items per submission.
        stored = await self._store.list_for_incident(self._incident.id)
        count = len(stored.data) if stored.data is not None else 0
        for user_id in self._request.add:
            if user_id in self._roles:
                results.append(PickResult(user_id, PickOutcome.HOLDS_ROLE))
                continue
            person = await self._person(user_id, ADD_ACTION)
            if isinstance(person, PickOutcome):
                results.append(PickResult(user_id, person))
                continue
            target = AuditTarget(_MEMBER_TARGET, f"{self._incident.id}/{person.id}")
            if stored.data is None or count >= self._policy.max_added:
                code = ErrorCode.INCIDENT_MEMBERS_LIMIT if stored.data is not None else ErrorCode.INCIDENT_MEMBER_WRITE_FAILED
                await self._audited(ADD_ACTION, target, code)
                results.append(PickResult(user_id, PickOutcome.LIMIT if stored.data is not None else PickOutcome.FAILED))
                continue
            member = IncidentMember(self._incident.id, person.id, MemberSource.ADDED, self._changer, self._request.at)
            written = await self._store.add(member)
            if not written.is_success:
                await self._audited(ADD_ACTION, target, ErrorCode.INCIDENT_MEMBER_WRITE_FAILED)
                results.append(PickResult(user_id, PickOutcome.FAILED))
            elif written.data is False:
                results.append(PickResult(user_id, PickOutcome.ALREADY))
            else:
                count += 1
                await self._audited(ADD_ACTION, target, None)
                self.invited.append(user_id)
                results.append(PickResult(user_id, PickOutcome.ADDED))
        return results

    async def removals(self) -> list[PickResult]:
        results: list[PickResult] = []
        for user_id in self._request.remove:
            found = await self._people.person_for(Account.slack(self._policy.slack_tenant or "", user_id))
            if not found.is_success:
                await self._audited(REMOVE_ACTION, self._account_target(user_id), ErrorCode.INCIDENT_MEMBER_WRITE_FAILED)
                results.append(PickResult(user_id, PickOutcome.FAILED))
                continue
            if found.data is None:
                # Only people are stored, so an account linked to nobody has no row to remove.
                results.append(PickResult(user_id, PickOutcome.UNLINKED))
                continue
            target = AuditTarget(_MEMBER_TARGET, f"{self._incident.id}/{found.data.id}")
            deleted = await self._store.remove(self._incident.id, found.data.id)
            if not deleted.is_success:
                await self._audited(REMOVE_ACTION, target, ErrorCode.INCIDENT_MEMBER_WRITE_FAILED)
                results.append(PickResult(user_id, PickOutcome.FAILED))
                continue
            await self._audited(REMOVE_ACTION, target, None)
            accounts = await self._accounts_of(found.data.id, user_id)
            if accounts & self._roles:
                results.append(PickResult(user_id, PickOutcome.REMOVED_KEEPS_ROLE))
            else:
                self.removed.extend(account for account in sorted(accounts) if account not in self.removed)
                results.append(PickResult(user_id, PickOutcome.REMOVED))
        return results

    async def _accounts_of(self, person_id: str, picked: str) -> set[str]:
        """Every Slack account of the removed person, since the row is per person; the picked one when unreadable."""
        accounts = await slack_accounts(self._people, self._policy.slack_tenant, person_id)
        if accounts is None:
            self._log.warning("incident_member_accounts_unreadable", person_id=person_id)
            self.unread = OperationResult.transient_error(
                "The removed member's other Slack accounts could not be read", ErrorCode.INCIDENT_MEMBER_WRITE_FAILED
            )
            return {picked}
        return accounts | {picked}

    def _account_target(self, user_id: str) -> AuditTarget:
        return AuditTarget(_MEMBER_TARGET, f"{self._incident.id}/slack:{user_id}")

    async def _person(self, user_id: str, action: str) -> Person | PickOutcome:
        found = await self._people.person_for(Account.slack(self._policy.slack_tenant or "", user_id))
        target = self._account_target(user_id)
        if not found.is_success:
            await self._audited(action, target, ErrorCode.INCIDENT_MEMBER_WRITE_FAILED)
            return PickOutcome.FAILED
        if found.data is None:
            await self._audited(action, target, ErrorCode.PERSON_NOT_LINKED)
            return PickOutcome.UNLINKED
        if found.data.status is not PersonStatus.ACTIVE:
            await self._audited(
                action, AuditTarget(_MEMBER_TARGET, f"{self._incident.id}/{found.data.id}"), ErrorCode.PERSON_INACTIVE
            )
            return PickOutcome.INACTIVE
        return found.data

    async def _audited(self, action: str, target: AuditTarget, error_code: ErrorCode | None) -> None:
        await _record(self._audit, self._caller, action, target, self._request.at, error_code, self._log)


async def _record(
    audit: AuditTrail,
    caller: AuditCaller,
    action: str,
    target: AuditTarget,
    at: datetime,
    error_code: ErrorCode | None,
    log: structlog.stdlib.BoundLogger,
) -> None:
    """Record one audit event after the write; a failed record is logged and never undoes the change."""
    if error_code is None:
        outcome = AuditOutcome.APPLIED
    elif error_code is ErrorCode.INCIDENT_MEMBER_WRITE_FAILED:
        outcome = AuditOutcome.FAILED
    else:
        outcome = AuditOutcome.REFUSED
    recorded = await audit.record(
        AuditEvent(
            actor=caller.actor,
            action=action,
            target=target,
            outcome=outcome,
            surface=caller.surface,
            occurred_at=at,
            error_code=error_code,
            source_address=caller.source_address,
        )
    )
    if not recorded.is_success:
        log.error("incident_member_audit_failed", action=action, target_id=target.id, error_code=recorded.error_code)


async def _follow(
    conversations: IncidentConversation,
    incident: Incident,
    invited: Sequence[str],
    removed: Sequence[str],
    log: structlog.stdlib.BoundLogger,
    *,
    unread: OperationResult[None] | None = None,
) -> StageResult:
    """Invite who was added and remove who was taken off, in a private conversation only.

    ``unread`` is a removed person's accounts read that failed: only the picked account was kicked,
    so the step is reported failed for the submitter to check the channel.
    """
    if not invited and not removed:
        return StageResult(StageOutcome.SKIPPED, reason="nothing_changed")
    conversation = incident.conversation
    if conversation is None:
        return StageResult(StageOutcome.SKIPPED, reason="no_conversation")
    private = await conversations.is_private(conversation)
    if not private.is_success:
        log.warning("incident_members_conversation_unreadable", error_code=private.error_code)
        return StageResult(StageOutcome.FAILED, status=private.status, error_code=private.error_code)
    if private.data is not True:
        return StageResult(StageOutcome.SKIPPED, reason="public")
    failed: OperationResult[None] | None = unread
    if invited:
        result = await conversations.invite(conversation, list(invited))
        failed = failed or (None if result.is_success else result)
    for user_id in removed:
        result = await conversations.remove(conversation, user_id)
        failed = failed or (None if result.is_success else result)
    if failed is not None:
        log.warning("incident_members_conversation_failed", error_code=failed.error_code)
        return StageResult(StageOutcome.FAILED, status=failed.status, error_code=failed.error_code)
    return StageResult(StageOutcome.DONE)
