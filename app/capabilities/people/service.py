"""The IdP identity import: one run reads a tenant's directory listing and brings the people table in line with it.

The IdP is the authority for who exists (decisions/people-and-accounts.md). A run lists every user
of the tenant through the directory capability, skips guests, the user members (direct or nested) of the
configured non-human groups and users of another tenant, and then, per identity keyed by its directory id:
creates a person for an active member not yet known, refreshes the profile its primary identity
supplies (display name, email, and the manager held as a person id), turns an identity inactive when
the user is suspended, archived, out of scope or absent from the listing, and active again when they
return. A person goes inactive only when none of their identities stays active, and is never deleted.

Nothing is written to the IdP. A failed listing or identity read writes nothing; more deactivations
than ``max_deactivations``, or a listing that keeps no active member, deactivate nobody that run (the guard).
A permanent refusal for one user is counted and the run goes on; a transient store error stops it,
and the next run, which is idempotent, picks up the rest. A dry run computes the same counts and
writes nothing. The run reports counts only, never personal data (decisions/observability.md).

The Slack account import (``SlackAccountImport``) and the Backstage caller resolver
(``BackstageCallerResolver``) apply one sso_email rule. The resolver runs at the HTTP entry point:
a linked account resolves through its stored link only, never by email; one not yet linked links
by sso_email when the rule allows it. It never refuses: an unlinked caller is ``unlinked``, one
whose records could not be read ``unresolved``, for the consumer to deny (decisions/security.md).
Nothing naming a person is cached, so an unlink stops resolving at once; an account that matched
nobody is decided again only after a bounded, per-process retry window.
"""

import asyncio
import hashlib
import uuid
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

import structlog

from capabilities.audit.api import AuditCaller, entrypoint_caller, job_caller
from capabilities.directory.api import DirectoryProvider, DirectoryUser
from capabilities.people.api import Platform
from capabilities.people.domain import (
    Account,
    AccountState,
    Delivery,
    DeliveryFailure,
    EmailKeyer,
    FlagReason,
    Identity,
    IdentityProvider,
    IdentityState,
    LinkEvidence,
    LinkNotice,
    LinkNoticeDraft,
    NoticeBy,
    PersonStatus,
    Profile,
    Provenance,
    Recheck,
    SlackMember,
    SlackMembership,
    SlackReader,
    SsoEmailSource,
    Verdict,
    decide_sso_email,
    recheck_sso_email,
)
from capabilities.people.interfaces import DirectMessages, SlackMembers
from capabilities.people.settings import ImportMode
from capabilities.people.store.people import RecordPeople
from contracts.i18n.translator import Translator
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.security import ActorKind, ActorReference, PersonLink, UnresolvedReason

GOOGLE_IMPORT_JOB = "people.google_import"
SLACK_IMPORT_JOB = "people.slack_import"
LINK_NOTICE_JOB = "people.link_notice"

# A run stops this long before its lease expires (at most a tenth of a short lease), so no other
# replica can start the same import while it still writes (decisions/reliability.md).
RUN_DEADLINE_MARGIN_SECONDS = 60


def run_deadline_seconds(lease_ttl_seconds: int) -> int:
    """The longest one leased import run may take: its lease, less a margin."""
    return lease_ttl_seconds - min(RUN_DEADLINE_MARGIN_SECONDS, lease_ttl_seconds // 10)


# The fingerprint's version: a new profile attribute bumps it, so every person is refreshed once.
FINGERPRINT_VERSION = "v1"


class Departure(StrEnum):
    """Why an identity turns inactive: the IdP suspended or archived the user, or the listing no longer keeps them."""

    SUSPENDED = "suspended"
    ARCHIVED = "archived"
    OUT_OF_SCOPE = "out_of_scope"
    ABSENT = "absent"


@dataclass(frozen=True, slots=True)
class ImportPolicy:
    """Which IdP tenant a run imports, which users it skips, and its bounds."""

    idp: IdentityProvider
    tenant: str
    non_human_groups: tuple[str, ...] = ()
    max_deactivations: int = 25
    max_identities: int = 20000


@dataclass(slots=True)
class ImportReport:
    """The counts of one run; ``applied`` False for a dry run, which counts what it would write."""

    applied: bool
    listed: int = 0
    skipped_guest: int = 0
    skipped_non_human: int = 0
    skipped_other_tenant: int = 0
    skipped_inactive: int = 0
    created: int = 0
    refreshed: int = 0
    unchanged: int = 0
    reactivated: int = 0
    deactivated: int = 0
    would_deactivate: int = 0
    manager_unresolved: int = 0
    email_keyed: int = 0
    failed: int = 0
    guard_tripped: bool = False
    stopped: bool = False


@dataclass(slots=True)
class _Plan:
    kept: dict[str, DirectoryUser] = field(default_factory=dict)
    members_by_email: dict[str, str] = field(default_factory=dict)
    out_of_scope: set[str] = field(default_factory=set)
    creates: list[DirectoryUser] = field(default_factory=list)
    reactivations: list[Identity] = field(default_factory=list)
    deactivations: list[tuple[Identity, Departure]] = field(default_factory=list)


def fingerprint(profile: Profile) -> str:
    """A versioned digest of the profile an import writes, kept on the identity's claim to skip unchanged users."""
    joined = "\x1f".join((profile.display_name or "", profile.email or "", profile.manager_id or ""))
    return f"{FINGERPRINT_VERSION}:{hashlib.sha256(joined.encode()).hexdigest()}"


def _no_email_key_secret[T]() -> OperationResult[T]:
    return OperationResult.permanent_error(
        message="[people] email_key_secret is unset, so no email key can be derived",
        error_code=ErrorCode.PEOPLE_EMAIL_KEY_UNCONFIGURED,
    )


def _planned_person_id(user: DirectoryUser) -> str:
    """A stand-in person id for a person a dry run would create, so its manager refreshes count as applying them would."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"dry-run:{user.provider_user_id}"))


def _is_disabled(user: DirectoryUser) -> Departure | None:
    if user.archived:
        return Departure.ARCHIVED
    if user.is_active is False:
        return Departure.SUSPENDED
    return None


class IdentityImport:
    """One IdP tenant's import into the people store, run by its job or, later, on demand."""

    def __init__(
        self,
        people: RecordPeople,
        directory: DirectoryProvider,
        policy: ImportPolicy,
        caller: AuditCaller | None = None,
    ) -> None:
        self._people = people
        self._directory = directory
        self._policy = policy
        self._caller = caller or job_caller(GOOGLE_IMPORT_JOB)

    def _key_value(self, email: str | None) -> str | None:
        key = self._people.email_key(email)
        return key.value if key else None

    async def run(self, *, apply: bool) -> OperationResult[ImportReport]:
        """List the tenant, plan the changes and, when ``apply``, write them; an error result writes nothing.

        Without an email key secret the run fails before listing: identities written without their
        key could never be matched.
        """
        if self._people.keyer is None:
            return _no_email_key_secret()
        listing = await asyncio.to_thread(self._directory.list_users)
        if not listing.is_success:
            return OperationResult.error(listing.status, listing.message or "the directory listing failed", listing.error_code)
        non_human = await self._non_human_ids()
        if not non_human.is_success or non_human.data is None:
            return OperationResult.error(
                non_human.status, non_human.message or "a non-human group could not be read", non_human.error_code
            )
        states = await self._people.identities_in(self._policy.idp, self._policy.tenant, max_items=self._policy.max_identities)
        if not states.is_success:
            return OperationResult.error(states.status, states.message or "the identity read failed", states.error_code)
        report = ImportReport(applied=apply)
        users = listing.data or []
        by_subject = {state.identity.subject: state for state in states.data or () if state.person_id is not None}
        plan = self._plan(users, by_subject, non_human.data, report)
        if len(by_subject) + len(plan.creates) > self._policy.max_identities:
            return OperationResult.permanent_error(
                message=f"the tenant would hold more than {self._policy.max_identities} identities",
                error_code=ErrorCode.PEOPLE_IDENTITIES_LIMIT_EXCEEDED,
            )
        if apply:
            await self._apply(plan, by_subject, report)
        else:
            report.created = len(plan.creates)
            report.reactivated = len(plan.reactivations)
            planned = {user.provider_user_id: _planned_person_id(user) for user in plan.creates}
            refreshes = self._refreshes(plan, by_subject, planned, report)
            report.email_keyed = sum(1 for _, _, key_only in refreshes if key_only)
            report.refreshed = len(refreshes) - report.email_keyed
        return OperationResult.success(data=report)

    async def _non_human_ids(self) -> OperationResult[frozenset[str]]:
        """The Directory ids of the USER members, direct or nested, of every configured non-human group.

        Any group the directory cannot read, or does not know, fails the whole set: a partial set
        would let non-human accounts become people.
        """
        ids: set[str] = set()
        for group in self._policy.non_human_groups:
            members = await asyncio.to_thread(self._directory.get_group_members, group, {"USER"})
            if not members.is_success:
                return OperationResult.error(members.status, members.message or "group read failed", members.error_code)
            ids |= {m.provider_user_id for m in members.data or () if m.member_type == "USER" and m.provider_user_id}
        return OperationResult.success(data=frozenset(ids))

    def _plan(
        self, users: Sequence[DirectoryUser], states: dict[str, IdentityState], non_human: frozenset[str], report: ImportReport
    ) -> _Plan:
        plan = _Plan()
        report.listed = len(users)
        for user in users:
            if user.tenant_id is not None and user.tenant_id != self._policy.tenant:
                report.skipped_other_tenant += 1
                plan.out_of_scope.add(user.provider_user_id)
            elif user.is_guest:
                report.skipped_guest += 1
                plan.out_of_scope.add(user.provider_user_id)
            elif user.provider_user_id in non_human:
                report.skipped_non_human += 1
                plan.out_of_scope.add(user.provider_user_id)
            else:
                plan.kept[user.provider_user_id] = user
        plan.members_by_email = {user.email: subject for subject, user in plan.kept.items() if _is_disabled(user) is None}
        for subject, user in plan.kept.items():
            state = states.get(subject)
            departure = _is_disabled(user)
            if state is None:
                if departure is None:
                    plan.creates.append(user)
                else:
                    report.skipped_inactive += 1
            elif departure is not None and state.active:
                plan.deactivations.append((state.identity, departure))
            elif departure is None and not state.active:
                plan.reactivations.append(state.identity)
        for subject, state in states.items():
            if subject not in plan.kept and state.active:
                gone = Departure.OUT_OF_SCOPE if subject in plan.out_of_scope else Departure.ABSENT
                plan.deactivations.append((state.identity, gone))
        report.would_deactivate = len(plan.deactivations)
        report.guard_tripped = bool(plan.deactivations) and (
            len(plan.deactivations) > self._policy.max_deactivations or not plan.members_by_email
        )
        return plan

    def _identity(self, user: DirectoryUser) -> Identity:
        return Identity(self._policy.idp, self._policy.tenant, user.provider_user_id)

    def _profile(self, user: DirectoryUser, plan: _Plan, person_ids: dict[str, str], report: ImportReport) -> Profile:
        """The profile to hold: the manager resolved through the kept, active listing to a person id when known."""
        manager_id: str | None = None
        if user.manager_email:
            manager_subject = plan.members_by_email.get(user.manager_email)
            if manager_subject is None:
                report.manager_unresolved += 1
            else:
                manager_id = person_ids.get(manager_subject)
        return Profile(display_name=user.display_name, email=user.email, manager_id=manager_id)

    def _refreshes(
        self, plan: _Plan, states: dict[str, IdentityState], created: dict[str, str], report: ImportReport
    ) -> list[tuple[DirectoryUser, Profile, bool]]:
        """The active users with a person whose profile differs from the fingerprint their claim holds.

        A person created in this run (in a dry run, one it would create, under a stand-in id) holds
        the fingerprint of its profile without a manager, so a manager resolved in the same run is a
        refresh in both modes. A claim whose profile is unchanged but whose email key is missing or
        stale is refreshed for its key only (the third value), which writes the claim and no person.
        """
        person_ids = {subject: state.person_id for subject, state in states.items() if state.person_id} | created
        changed: list[tuple[DirectoryUser, Profile, bool]] = []
        for subject, user in plan.kept.items():
            if _is_disabled(user) is not None:
                continue
            profile = self._profile(user, plan, person_ids, report)
            if subject in created:
                stored: str | None = fingerprint(Profile(display_name=user.display_name, email=user.email))
            elif subject in states:
                stored = states[subject].fingerprint
            else:
                continue
            if stored != fingerprint(profile):
                changed.append((user, profile, False))
            elif subject not in created and states[subject].email_key != self._key_value(user.email):
                changed.append((user, profile, True))
            elif subject not in created:
                report.unchanged += 1
        return changed

    async def _apply(self, plan: _Plan, states: dict[str, IdentityState], report: ImportReport) -> None:
        created: dict[str, str] = {}
        for user in plan.creates:
            profile = Profile(display_name=user.display_name, email=user.email)
            result = await self._people.create_person(
                self._caller, self._identity(user), profile, fingerprint=fingerprint(profile)
            )
            if result.is_success and result.data is not None:
                created[user.provider_user_id] = result.data.id
                report.created += 1
            elif self._failed(result, report):
                return
        for identity in plan.reactivations:
            reactivated = await self._people.set_identity_active(self._caller, identity, active=True, reason="listed")
            if reactivated.is_success:
                report.reactivated += 1
            elif self._failed(reactivated, report):
                return
        for user, profile, key_only in self._refreshes(plan, states, created, report):
            refreshed = await self._people.refresh_profile(
                self._caller,
                self._identity(user),
                profile,
                fingerprint=fingerprint(profile),
                known=states.get(user.provider_user_id),
            )
            if refreshed.is_success:
                if refreshed.data:
                    report.refreshed += 1
                elif key_only:
                    report.email_keyed += 1
                else:
                    report.unchanged += 1
            elif self._failed(refreshed, report):
                return
        if report.guard_tripped:
            return
        for identity, departure in plan.deactivations:
            deactivated = await self._people.set_identity_active(self._caller, identity, active=False, reason=departure.value)
            if deactivated.is_success:
                report.deactivated += 1
            elif self._failed(deactivated, report):
                return

    @staticmethod
    def _failed(result: OperationResult[Any], report: ImportReport) -> bool:
        """Count a failed write; whether the run must stop (a transient error the next run retries)."""
        report.failed += 1
        if result.status is OperationStatus.TRANSIENT_ERROR:
            report.stopped = True
        return report.stopped


def _today() -> date:
    return datetime.now(UTC).date()


@dataclass(frozen=True, slots=True)
class SlackImportPolicy:
    """Which Slack tenant a run imports, the sso_email source its accounts may link through, and its bounds.

    ``tenant`` keys the accounts (the Enterprise org when configured, else the workspace);
    ``team_id`` and ``enterprise_id`` say which listed users belong to it.
    """

    tenant: str
    team_id: str | None
    enterprise_id: str | None
    source: SsoEmailSource | None
    max_deactivations: int = 25
    max_accounts: int = 20000
    max_identities: int = 20000
    reconfirm_days: int = 365
    notice: bool = False


@dataclass(slots=True)
class SlackImportReport:
    """The counts of one Slack run; ``applied`` False for a dry run, which counts what it would write."""

    applied: bool
    listed: int = 0
    skipped_bot: int = 0
    skipped_other_tenant: int = 0
    skipped_deleted: int = 0
    created: int = 0
    refreshed: int = 0
    unchanged: int = 0
    reactivated: int = 0
    deactivated: int = 0
    would_deactivate: int = 0
    linked: int = 0
    link_ineligible: int = 0
    link_no_source: int = 0
    link_unconfirmed_source: int = 0
    link_non_ascii: int = 0
    link_domain_refused: int = 0
    link_no_match: int = 0
    link_ambiguous: int = 0
    link_conflict: int = 0
    flagged_new: int = 0
    flagged_open: int = 0
    unflagged: int = 0
    email_not_lowercase: int = 0
    failed: int = 0
    guard_tripped: bool = False
    enterprise_unconfigured: bool = False
    stopped: bool = False


_VERDICT_COUNTS = {
    Verdict.INELIGIBLE: "link_ineligible",
    Verdict.NO_SOURCE: "link_no_source",
    Verdict.SOURCE_UNCONFIRMED: "link_unconfirmed_source",
    Verdict.NON_ASCII: "link_non_ascii",
    Verdict.DOMAIN_REFUSED: "link_domain_refused",
    Verdict.NO_MATCH: "link_no_match",
    Verdict.AMBIGUOUS: "link_ambiguous",
}


@dataclass(slots=True)
class _SlackPlan:
    creates: list[tuple[Account, SlackMember]] = field(default_factory=list)
    reactivations: list[tuple[Account, SlackMember, AccountState]] = field(default_factory=list)
    refreshes: list[tuple[Account, SlackMember, AccountState]] = field(default_factory=list)
    deactivations: list[tuple[Account, SlackMember | None, AccountState]] = field(default_factory=list)
    links: list[tuple[Account, str, LinkEvidence]] = field(default_factory=list)
    flags: list[tuple[Account, str, FlagReason]] = field(default_factory=list)
    unflags: list[tuple[Account, str]] = field(default_factory=list)
    members_kept: int = 0


@dataclass(slots=True)
class _Identities:
    active_by_key: dict[str, list[IdentityState]] = field(default_factory=dict)
    keys_by_person: dict[str, list[str]] = field(default_factory=dict)


class SlackAccountImport:
    """The configured Slack workspace's import into account claims, linking full SSO members by sso_email.

    A run lists every user of the workspace and, per account keyed by the Slack user id: creates an
    unlinked claim with the user's display name, email and membership; refreshes a changed one;
    turns it inactive when Slack deletes the user or the listing no longer holds it, and active
    again when the user returns. Bots, users of another organisation or workspace and deleted users
    never seen are not stored. An account not yet linked links by sso_email when the rule allows it
    (``decide_sso_email``); each sso_email link is re-checked and flagged, never moved, when its
    basis no longer holds, and its flag clears when the basis returns (``recheck_sso_email``).

    Nothing is written to Slack. A failed listing or read writes nothing, nor does a listing carrying
    Enterprise ids when no Enterprise org is configured (the ids would change under the accounts).
    More deactivations than ``max_deactivations``, or a listing with no full member, deactivate
    nobody (the guard). A transient store error stops the run, which the next run resumes. A dry
    run counts and writes nothing; the report holds counts only (decisions/observability.md).
    """

    def __init__(
        self,
        people: RecordPeople,
        members: SlackMembers,
        policy: SlackImportPolicy,
        caller: AuditCaller | None = None,
        *,
        today: Callable[[], date] = _today,
    ) -> None:
        self._people = people
        self._members = members
        self._policy = policy
        self._caller = caller or job_caller(SLACK_IMPORT_JOB)
        self._today = today

    def _key_value(self, email: str | None) -> str | None:
        key = self._people.email_key(email)
        return key.value if key else None

    async def run(self, *, apply: bool) -> OperationResult[SlackImportReport]:
        """List the workspace, plan the changes and, when ``apply``, write them; an error result writes nothing.

        Without an email key secret the run fails before listing: no account could be matched.
        """
        keyer = self._people.keyer
        if keyer is None:
            return _no_email_key_secret()
        listing = await self._members.list_members()
        if not listing.is_success:
            return OperationResult.error(listing.status, listing.message or "the Slack listing failed", listing.error_code)
        members = listing.data or []
        report = SlackImportReport(applied=apply, listed=len(members))
        if self._policy.enterprise_id is None and any(member.enterprise_id for member in members):
            report.enterprise_unconfigured = True
            return OperationResult.success(data=report)
        accounts = await self._people.accounts_in(Platform.SLACK, self._policy.tenant, max_items=self._policy.max_accounts)
        if not accounts.is_success:
            return OperationResult.error(accounts.status, accounts.message or "the account read failed", accounts.error_code)
        identities = await self._identities()
        if not identities.is_success or identities.data is None:
            return OperationResult.error(
                identities.status, identities.message or "the identity read failed", identities.error_code
            )
        known = {state.account.account_id: state for state in accounts.data or ()}
        plan = self._plan(members, known, identities.data, report, keyer)
        if len(known) + len(plan.creates) > self._policy.max_accounts:
            return OperationResult.permanent_error(
                message=f"the tenant would hold more than {self._policy.max_accounts} accounts",
                error_code=ErrorCode.PEOPLE_ACCOUNTS_LIMIT_EXCEEDED,
            )
        if apply:
            await self._apply(plan, report)
        else:
            report.created = len(plan.creates)
            report.reactivated = len(plan.reactivations)
            report.refreshed = len(plan.refreshes)
            report.linked = len(plan.links)
            report.flagged_new = len(plan.flags)
            report.unflagged = len(plan.unflags)
        return OperationResult.success(data=report)

    async def _identities(self) -> OperationResult[_Identities]:
        """The source IdP tenant's held identities: the active ones by email key, and every key by person."""
        source = self._policy.source
        found = _Identities()
        if source is None:
            return OperationResult.success(data=found)
        read = await self._people.identities_in(source.idp, source.idp_tenant, max_items=self._policy.max_identities)
        if not read.is_success:
            return OperationResult.error(read.status, read.message or "the identity read failed", read.error_code)
        for state in read.data or ():
            if state.person_id is None or state.email_key is None:
                continue
            found.keys_by_person.setdefault(state.person_id, []).append(state.email_key)
            if state.active:
                found.active_by_key.setdefault(state.email_key, []).append(state)
        return OperationResult.success(data=found)

    def _in_tenant(self, member: SlackMember) -> bool:
        if member.stranger:
            return False
        if self._policy.enterprise_id is not None:
            return member.enterprise_id == self._policy.enterprise_id
        return member.team_id == self._policy.team_id

    def _plan(
        self,
        members: Sequence[SlackMember],
        known: dict[str, AccountState],
        identities: _Identities,
        report: SlackImportReport,
        keyer: EmailKeyer,
    ) -> _SlackPlan:
        plan = _SlackPlan()
        seen: set[str] = set()
        today = self._today()
        for member in members:
            if member.bot:
                report.skipped_bot += 1
                continue
            if not member.user_id or not self._in_tenant(member):
                report.skipped_other_tenant += 1
                continue
            state = known.get(member.user_id)
            if member.deleted and state is None:
                report.skipped_deleted += 1
                continue
            seen.add(member.user_id)
            if member.email and member.email != member.email.lower():
                report.email_not_lowercase += 1
            account = Account.slack(self._policy.tenant, member.user_id)
            active = not member.deleted
            eligible = active and member.membership is SlackMembership.MEMBER and member.email_confirmed
            if eligible:
                plan.members_kept += 1
            self._plan_claim(plan, account, member, state, report)
            if not active:
                continue
            if state is None or state.person_id is None:
                decision = decide_sso_email(
                    member.email,
                    eligible=eligible,
                    source=self._policy.source,
                    active_by_key=identities.active_by_key,
                    today=today,
                    reconfirm_days=self._policy.reconfirm_days,
                    keyer=keyer,
                )
                if decision.verdict is Verdict.LINK and decision.identity and decision.identity.person_id and decision.evidence:
                    plan.links.append((account, decision.identity.person_id, decision.evidence))
                else:
                    counter = _VERDICT_COUNTS[decision.verdict]
                    setattr(report, counter, getattr(report, counter) + 1)
            elif state.provenance is Provenance.SSO_EMAIL:
                self._plan_recheck(plan, account, member, state, eligible, identities, report)
        for account_id, state in known.items():
            if account_id not in seen and state.active:
                plan.deactivations.append((state.account, None, state))
        report.would_deactivate = len(plan.deactivations)
        report.guard_tripped = bool(plan.deactivations) and (
            len(plan.deactivations) > self._policy.max_deactivations or plan.members_kept == 0
        )
        return plan

    @staticmethod
    def _plan_claim(
        plan: _SlackPlan, account: Account, member: SlackMember, state: AccountState | None, report: SlackImportReport
    ) -> None:
        if state is None:
            plan.creates.append((account, member))
        elif state.active and member.deleted:
            plan.deactivations.append((account, member, state))
        elif not state.active and not member.deleted:
            plan.reactivations.append((account, member, state))
        elif (state.display_name, state.email, state.membership) != (member.display_name, member.email, member.membership):
            plan.refreshes.append((account, member, state))
        else:
            report.unchanged += 1

    def _plan_recheck(
        self,
        plan: _SlackPlan,
        account: Account,
        member: SlackMember,
        state: AccountState,
        eligible: bool,
        identities: _Identities,
        report: SlackImportReport,
    ) -> None:
        if state.person_id is None:
            return
        account_key = self._key_value(member.email)
        person_keys = identities.keys_by_person.get(state.person_id, [])
        if state.evidence is not None and state.evidence.identity_key in person_keys:
            identity_key: str | None = state.evidence.identity_key
        else:
            identity_key = person_keys[0] if person_keys else None
        current = LinkEvidence(account_key, identity_key) if account_key and identity_key else None
        action, reason = recheck_sso_email(
            state.evidence,
            state.flag_reason,
            current=current,
            active_matches=len(identities.active_by_key.get(account_key or "", ())),
            eligible=eligible,
            source_present=self._policy.source is not None,
        )
        if action is Recheck.FLAG and reason is not None:
            plan.flags.append((account, state.person_id, reason))
        elif action is Recheck.OPEN:
            report.flagged_open += 1
        elif action is Recheck.UNFLAG:
            plan.unflags.append((account, state.person_id))

    async def _apply(self, plan: _SlackPlan, report: SlackImportReport) -> None:
        saves: list[tuple[Account, SlackMember, AccountState | None, str]] = [
            *((account, member, None, "created") for account, member in plan.creates),
            *((account, member, known, "reactivated") for account, member, known in plan.reactivations),
            *((account, member, known, "refreshed") for account, member, known in plan.refreshes),
        ]
        for account, member, known, counter in saves:
            saved = await self._people.save_account(
                account,
                display_name=member.display_name,
                email=member.email,
                membership=member.membership,
                active=True,
                known=known,
            )
            if saved.is_success:
                setattr(report, counter, getattr(report, counter) + 1)
            elif self._failed(saved, report):
                return
        if not report.guard_tripped:
            for account, listed, known in plan.deactivations:
                deactivated = await self._people.save_account(
                    account,
                    display_name=listed.display_name if listed else known.display_name,
                    email=listed.email if listed else known.email,
                    membership=listed.membership if listed else known.membership or SlackMembership.MEMBER,
                    active=False,
                    known=known,
                )
                if deactivated.is_success:
                    report.deactivated += 1
                elif self._failed(deactivated, report):
                    return
        for account, person_id, evidence in plan.links:
            linked = await self._people.link_sso_email(
                self._caller,
                person_id,
                account,
                evidence,
                notice=LinkNoticeDraft(NoticeBy.IMPORT) if self._policy.notice else None,
            )
            if linked.is_success:
                report.linked += 1
            elif linked.error_code == ErrorCode.ALREADY_CLAIMED:
                report.link_conflict += 1
            elif self._failed(linked, report):
                return
        for account, person_id, reason in plan.flags:
            flagged = await self._people.flag_link(self._caller, person_id, account, reason)
            if flagged.is_success:
                report.flagged_new += 1
            elif self._failed(flagged, report):
                return
        for account, person_id in plan.unflags:
            unflagged = await self._people.unflag_link(self._caller, person_id, account)
            if unflagged.is_success:
                report.unflagged += 1
            elif self._failed(unflagged, report):
                return

    @staticmethod
    def _failed(result: OperationResult[Any], report: SlackImportReport) -> bool:
        """Count a failed write; whether the run must stop (a transient error the next run retries)."""
        report.failed += 1
        if result.status is OperationStatus.TRANSIENT_ERROR:
            report.stopped = True
        return report.stopped


logger = structlog.get_logger(__name__)
ENTRY_POINT = "backstage"
LINK_FAILED = "people_caller_link_failed"


@dataclass(frozen=True, slots=True)
class CallerLinkPolicy:
    """What the resolver does, which issuers may link by sso_email, and the retry window's bounds."""

    mode: ImportMode
    sources: Mapping[str, SsoEmailSource]
    reconfirm_days: int
    retry_seconds: int
    retry_max_entries: int
    notice: bool = False


class _RetryWindow:
    """The accounts that matched nobody, by when they were decided; the oldest is dropped when full."""

    def __init__(self, seconds: int, max_entries: int) -> None:
        self._span = timedelta(seconds=seconds)
        self._max_entries = max_entries
        self._decided: OrderedDict[Account, datetime] = OrderedDict()
        self._warned = False

    def holds(self, account: Account, now: datetime) -> bool:
        decided = self._decided.get(account)
        return decided is not None and now - decided < self._span

    def remember(self, account: Account, now: datetime) -> None:
        self._decided.pop(account, None)
        while self._decided and now - next(iter(self._decided.values())) >= self._span:
            self._decided.popitem(last=False)
        if len(self._decided) >= self._max_entries:
            self._decided.popitem(last=False)
            if not self._warned:
                logger.warning("people_caller_link_retry_full", max_entries=self._max_entries)
                self._warned = True
        self._decided[account] = now

    def forget(self, account: Account) -> None:
        self._decided.pop(account, None)


def _failed[T](result: OperationResult[T]) -> PersonLink:
    logger.warning(LINK_FAILED, error_code=result.error_code or ErrorCode.UNEXPECTED_ERROR)
    return PersonLink.unresolved(UnresolvedReason.ERROR)


class BackstageCallerResolver:
    """Resolves Backstage callers to people per ``[people] backstage_link_mode``; one per process."""

    def __init__(
        self, people: RecordPeople, policy: CallerLinkPolicy, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._people = people
        self._policy = policy
        self._clock = clock
        self._retry = _RetryWindow(policy.retry_seconds, policy.retry_max_entries)
        self._warned_unconfigured = False

    @property
    def mode(self) -> ImportMode:
        """What the resolver does with a first-seen account: off, dry_run or apply."""
        return self._policy.mode

    async def resolve(self, actor: ActorReference, *, source_address: str | None = None) -> PersonLink:
        """The person behind the caller; never raises and never refuses.

        Off: unresolved (disabled). A machine: unlinked, with no lookup. dry_run reads and decides but
        writes nothing; apply also creates the account's claim, links it, flags or clears its link and
        moves its last-seen time once a day.
        """
        if self._policy.mode is ImportMode.OFF:
            return PersonLink.unresolved(UnresolvedReason.DISABLED)
        if actor.kind is not ActorKind.USER:
            return PersonLink.unlinked()
        if self._people.keyer is None:
            if not self._warned_unconfigured:
                logger.warning("people_caller_link_unconfigured", reason="email_key_secret")
                self._warned_unconfigured = True
            return PersonLink.unresolved(UnresolvedReason.DISABLED)
        account = Account(Platform.BACKSTAGE.value, actor.issuer, actor.subject)
        caller = entrypoint_caller(ENTRY_POINT, source_address)
        claim = await self._people.account_claim(account)
        if not claim.is_success:
            return _failed(claim)
        if claim.data is not None and claim.data.person_id is not None:
            return await self._linked(actor, claim.data, caller)
        now = self._clock()
        if self._retry.holds(account, now):
            return PersonLink.unlinked()
        return await self._first_seen(actor, account, claim.data, caller, now)

    async def _linked(self, actor: ActorReference, claim: AccountState, caller: AuditCaller) -> PersonLink:
        holder = claim.person_id
        if holder is None:
            return PersonLink.unlinked()
        person = await self._people.get_person(holder)
        if not person.is_success:
            return _failed(person)
        if person.data is None:
            logger.warning(LINK_FAILED, error_code=ErrorCode.NOT_FOUND, step="person")
            return PersonLink.unresolved(UnresolvedReason.ERROR)
        apply = self._policy.mode is ImportMode.APPLY
        flagged = claim.flag_reason is not None
        if claim.provenance is Provenance.SSO_EMAIL and claim.evidence is not None:
            rechecked = await self._recheck(actor, claim, holder, caller, apply=apply, survivor=person.data.id)
            if isinstance(rechecked, PersonLink):
                return rechecked
            flagged = rechecked
        if apply:
            await self._mark_seen(claim)
        if person.data.status is PersonStatus.ACTIVE:
            return PersonLink.linked(person.data.id, flagged=flagged)
        return PersonLink.inactive(person.data.id, flagged=flagged)

    async def _recheck(
        self,
        actor: ActorReference,
        claim: AccountState,
        holder: str,
        caller: AuditCaller,
        *,
        apply: bool,
        survivor: str,
    ) -> bool | PersonLink:
        """Flag the link when the token's email no longer gives its evidence, clear it when it does again; never move it.

        The evidence now is the token's email key and the key the holder's identity holds (the holder
        or, after a merge, its survivor), read with
        how many active identities of the source hold the token's key. Answers whether the link is
        flagged after this request (a flag whose clearing could not be written stays flagged), or
        unresolved when the identities cannot be read.
        """
        evidence = claim.evidence
        if evidence is None:
            return claim.flag_reason is not None
        source = self._policy.sources.get(actor.issuer)
        key = self._people.email_key(actor.display_email)
        current: LinkEvidence | None = None
        active_matches = 0
        if key is not None and source is not None:
            found = await self._people.identities_with_email_key(key, source.idp, source.idp_tenant)
            if not found.is_success:
                return _failed(found)
            states = found.data or ()
            active_matches = sum(1 for state in states if state.active and state.person_id)
            if any(state.person_id in (holder, survivor) for state in states):
                current = LinkEvidence(key.value, key.value)
        action, reason = recheck_sso_email(
            evidence,
            claim.flag_reason,
            current=current,
            active_matches=active_matches,
            eligible=actor.email_verified is not False,
            source_present=source is not None,
        )
        flagged = action in (Recheck.FLAG, Recheck.OPEN)
        if flagged:
            logger.warning("people_flagged_link_used", reason=str(reason or claim.flag_reason))
        if not apply:
            return flagged
        if action is Recheck.FLAG and reason is not None:
            written = await self._people.flag_link(caller, holder, claim.account, reason)
        elif action is Recheck.UNFLAG:
            written = await self._people.unflag_link(caller, holder, claim.account)
        else:
            return flagged
        if not written.is_success:
            logger.warning(LINK_FAILED, error_code=written.error_code or ErrorCode.UNEXPECTED_ERROR, step="flag")
            return True
        return flagged

    async def _mark_seen(self, claim: AccountState) -> None:
        today = self._clock().date()
        if claim.seen_at is not None and datetime.fromisoformat(claim.seen_at).date() >= today:
            return
        marked = await self._people.mark_account_seen(claim.account, self._clock().isoformat())
        if not marked.is_success:
            logger.warning(LINK_FAILED, error_code=marked.error_code or ErrorCode.UNEXPECTED_ERROR, step="seen")

    async def _first_seen(
        self, actor: ActorReference, account: Account, claim: AccountState | None, caller: AuditCaller, now: datetime
    ) -> PersonLink:
        source = self._policy.sources.get(actor.issuer)
        key = self._people.email_key(actor.display_email)
        active_by_key: dict[str, list[IdentityState]] = {}
        if key is not None and source is not None:
            found = await self._people.identities_with_email_key(key, source.idp, source.idp_tenant)
            if not found.is_success:
                return _failed(found)
            active_by_key[key.value] = [state for state in found.data or () if state.active and state.person_id]
        keyer = self._people.keyer
        if keyer is None:
            return PersonLink.unresolved(UnresolvedReason.DISABLED)
        decision = decide_sso_email(
            actor.display_email,
            eligible=actor.email_verified is not False,
            source=source,
            active_by_key=active_by_key,
            today=now.date(),
            reconfirm_days=self._policy.reconfirm_days,
            keyer=keyer,
        )
        logger.info(
            "people_caller_link_decided", verdict=decision.verdict.value, mode=self._policy.mode.value, issuer=actor.issuer
        )
        if self._policy.mode is not ImportMode.APPLY:
            self._retry.remember(account, now)
            return PersonLink.unlinked()
        if claim is None:
            created = await self._people.create_account_claim(account)
            if not created.is_success:
                return _failed(created)
        elif claim.seen_at is None or datetime.fromisoformat(claim.seen_at).date() < now.date():
            await self._mark_seen(claim)
        identity = decision.identity
        if decision.verdict is not Verdict.LINK or identity is None or identity.person_id is None or decision.evidence is None:
            self._retry.remember(account, now)
            return PersonLink.unlinked()
        draft = LinkNoticeDraft(NoticeBy.BACKSTAGE) if self._policy.notice else None
        linked = await self._people.link_sso_email(caller, identity.person_id, account, decision.evidence, notice=draft)
        if not linked.is_success and linked.error_code != ErrorCode.ALREADY_CLAIMED:
            return _failed(linked)
        self._retry.forget(account)
        reread = await self._people.account_claim(account)
        if not reread.is_success:
            return _failed(reread)
        if reread.data is None or reread.data.person_id is None:
            return PersonLink.unlinked()
        return await self._linked(actor, reread.data, caller)


# The catalogue keys the link notice reads (capabilities/people/locales), checked by the parity test.
NOTICE_DOMAIN = "people.link_notice"
NOTICE_KEYS = tuple(
    f"{NOTICE_DOMAIN}.{key}"
    for key in (
        "linked.self",
        "linked.other",
        "unlinked.self",
        "unlinked.other",
        "by.import",
        "by.backstage",
        "by.sre",
        "account.slack",
        "account.teams",
        "account.backstage",
        "reason",
        "not_you",
        "unnamed",
    )
)


def slack_text(value: str) -> str:
    """``value`` as plain text in Slack markup: ``&``, ``<`` and ``>`` escaped, so it can make no mention, link or command."""
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def date_token(value: datetime) -> str:
    """A Slack date token with the day and time, shown in the reader's own zone; the fallback is UTC."""
    fallback = value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"<!date^{int(value.timestamp())}^{{date_short}} {{time}}|{fallback}>"


class NoticeWording:
    """A link notice's text from the people catalogue, in the reader's language (decisions/languages.md).

    Every stored value (a name, a reason, an id) is escaped before it enters Slack markup; only the
    mentions and the date token the text means to make are made.

    ``languages`` is the language policy's choice for a reader's Slack locale: its match, else the
    instance's languages, the first of which is used.
    """

    def __init__(self, translator: Translator, languages: Callable[[str | None], tuple[str, ...]], contact_channel: str) -> None:
        self._translator = translator
        self._languages = languages
        self._contact_channel = contact_channel

    def text(self, notice: LinkNotice, *, locale: str | None, own: bool, person_name: str | None) -> str:
        """What changed, when, by whom, an admin's reason and where to report it; ``own`` when the reader is the account."""
        language = self._languages(locale)[0]

        def t(key: str, **variables: str) -> str:
            return self._translator.translate(f"{NOTICE_DOMAIN}.{key}", language, **variables)

        by = t(f"by.{notice.by.value}", admin=f"<@{slack_text(notice.admin_id)}>" if notice.admin_id else "")
        person = slack_text(person_name) if person_name else t("unnamed")
        variables = {"person": person, "when": date_token(notice.at), "by": by}
        if own:
            lines = [t(f"{notice.kind.value}.self", **variables)]
        else:
            account = t(f"account.{notice.account.platform}", id=slack_text(notice.account.account_id))
            lines = [t(f"{notice.kind.value}.other", account=account, **variables)]
        if notice.reason:
            lines.append(t("reason", reason=slack_text(notice.reason)))
        lines.append(t("not_you", channel=slack_text(self._contact_channel)))
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class LinkNoticePolicy:
    """The Slack tenant whose accounts read link notices, the contact channel and the most notices one run handles."""

    tenant: str
    contact_channel: str
    max_per_run: int


@dataclass(slots=True)
class LinkNoticeReport:
    """The counts of one link notice run; ``stopped`` says why it ended early, with the Slack code for a token fault."""

    listed: int = 0
    sent: int = 0
    undeliverable: int = 0
    retried: int = 0
    waiting_no_account: int = 0
    readers_sent: int = 0
    oldest_due_age_s: float = 0.0
    stopped: str = "none"
    slack_error: str | None = None


class LinkNoticeSender:
    """Sends due link notices as Slack direct messages (NIST SP 800-63C-4 3.8; SP 800-63B-4 4.6).

    A notice's readers are the Slack account it names and the person's other Slack accounts in the
    tenant that are linked and not flagged. Each reader is told at most once: how it ended is recorded
    on the notice under a version guard, so an overlapping run conflicts instead of telling them again.
    Delivery is at least once: a message sent just before a failed record is sent again on the next
    run, since a repeat is preferred to a lost notice. A notice closes once every reader is told or
    gone (counted undeliverable when none was told); a transient refusal keeps it due; a person with
    no Slack account keeps it due until one is linked. A rate limit, or a fault of the bot's own token,
    stops the run with every notice still due.
    """

    def __init__(
        self,
        people: RecordPeople,
        messages: DirectMessages,
        wording: NoticeWording,
        policy: LinkNoticePolicy,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._people = people
        self._messages = messages
        self._wording = wording
        self._policy = policy
        self._clock = clock

    async def run(self) -> OperationResult[LinkNoticeReport]:
        """Handle the oldest due notices, at most ``max_per_run``; a store read failure fails the run."""
        due = await self._people.due_link_notices(self._policy.max_per_run)
        if not due.is_success:
            return OperationResult.error(due.status, due.message or "the due link notices could not be read", due.error_code)
        notices = due.data or ()
        now = self._clock()
        report = LinkNoticeReport(listed=len(notices))
        if notices:
            report.oldest_due_age_s = round(max((now - notice.at).total_seconds() for notice in notices), 3)
        for notice in notices:
            stop = await self._deliver(notice, report)
            if stop is not None:
                report.stopped, report.slack_error = stop.outcome.value, stop.code
                break
        return OperationResult.success(data=report)

    async def _deliver(self, notice: LinkNotice, report: LinkNoticeReport) -> DeliveryFailure | None:
        """Tell the notice's readers not told yet and close it when all are done; a failure that stops the run."""
        readers = await self._readers(notice)
        if readers is None:
            report.retried += 1
            return None
        person_name, users = readers
        if not users:
            report.waiting_no_account += 1
            return None
        retry = False
        for user_id in users:
            if user_id in notice.told:
                continue
            refused = await self._tell(notice, user_id, own=user_id == self._own(notice), person_name=person_name)
            if refused is not None and refused.outcome in (Delivery.RATE_LIMITED, Delivery.OPERATOR_FAULT):
                return refused
            if refused is not None and refused.outcome is Delivery.RETRY:
                retry = True
                continue
            outcome = Delivery.SENT if refused is None else refused.outcome
            if outcome is Delivery.SENT:
                report.readers_sent += 1
            recorded = await self._people.record_notice_reader(notice, user_id, outcome)
            if not recorded.is_success or recorded.data is None:
                report.retried += 1
                return None
            notice = recorded.data
        if retry:
            report.retried += 1
            return None
        closed = await self._people.close_link_notice(notice)
        if not closed.is_success:
            report.retried += 1
            return None
        if Delivery.SENT in notice.told.values():
            report.sent += 1
        else:
            report.undeliverable += 1
        return None

    def _own(self, notice: LinkNotice) -> str | None:
        """The Slack user id the notice names, when it names a Slack account of the tenant."""
        account = notice.account
        if account.platform == Platform.SLACK.value and account.tenant == self._policy.tenant:
            return account.account_id
        return None

    async def _readers(self, notice: LinkNotice) -> tuple[str | None, list[str]] | None:
        """The person's display name and the Slack user ids to tell, the named account first; ``None`` when unreadable."""
        person = await self._people.get_person(notice.person_id)
        if not person.is_success:
            return None
        users: list[str] = []
        own = self._own(notice)
        if own is not None:
            users.append(own)
        if person.data is None:
            return None, users
        links = await self._people.links(person.data.id)
        if not links.is_success:
            return None
        for link in links.data or ():
            target = link.target
            if (
                isinstance(target, Account)
                and target.platform == Platform.SLACK.value
                and target.tenant == self._policy.tenant
                and link.flag_reason is None
                and target.account_id not in users
            ):
                users.append(target.account_id)
        return person.data.profile.display_name, users

    async def _tell(self, notice: LinkNotice, user_id: str, *, own: bool, person_name: str | None) -> DeliveryFailure | None:
        """Read the reader, then message them; ``None`` once Slack accepted the message, else why not."""
        reader = await self._messages.reader(user_id)
        if isinstance(reader, SlackReader) and (reader.deleted or reader.bot):
            reader = DeliveryFailure(Delivery.GONE, "deleted" if reader.deleted else "bot")
        if isinstance(reader, DeliveryFailure):
            return self._closed_for(notice, user_id, reader)
        text = self._wording.text(notice, locale=reader.locale, own=own, person_name=person_name)
        refused = await self._messages.send(user_id, text)
        if refused is not None:
            return self._closed_for(notice, user_id, refused)
        return None

    @staticmethod
    def _closed_for(notice: LinkNotice, user_id: str, failure: DeliveryFailure) -> DeliveryFailure:
        """The failure as given, logged once when it closes the notice for this reader."""
        if failure.outcome is Delivery.GONE:
            logger.warning("people_link_notice_undeliverable", notice=notice.key, user_id=user_id, slack_error=failure.code)
        return failure
