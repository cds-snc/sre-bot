"""The IdP identity import: one run reads a tenant's directory listing and brings the people table in line with it.

The IdP is the authority for who exists (decisions/people-and-accounts.md). A run lists every user
of the tenant through the directory capability, skips guests, users of the configured non-human
organisational units and users of another tenant, and then, per identity keyed by its directory id:
creates a person for an active member not yet known, refreshes the profile its primary identity
supplies (display name, email, and the manager held as a person id), turns an identity inactive when
the user is suspended, archived, out of scope or absent from the listing, and active again when they
return. A person goes inactive only when none of their identities stays active, and is never deleted.

Nothing is written to the IdP. A failed listing or identity read writes nothing; more deactivations
than ``max_deactivations``, or a listing that keeps no active member, deactivate nobody that run (the guard).
A permanent refusal for one user is counted and the run goes on; a transient store error stops it,
and the next run, which is idempotent, picks up the rest. A dry run computes the same counts and
writes nothing. The run reports counts only, never personal data (decisions/observability.md).
"""

import asyncio
import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from capabilities.audit.api import AuditCaller, job_caller
from capabilities.directory.api import DirectoryProvider, DirectoryUser
from capabilities.people.domain import Identity, IdentityProvider, IdentityState, Profile
from capabilities.people.store import RecordPeople
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus

GOOGLE_IMPORT_JOB = "people.google_import"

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
    non_human_org_units: tuple[str, ...] = ()
    max_deactivations: int = 25
    max_identities: int = 20000

    def is_non_human(self, user: DirectoryUser) -> bool:
        """Whether the user sits in a configured non-human unit or a unit beneath it."""
        path = (user.org_unit_path or "").rstrip("/")
        return any(path == unit or path.startswith(f"{unit}/") for unit in self.non_human_org_units)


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

    async def run(self, *, apply: bool) -> OperationResult[ImportReport]:
        """List the tenant, plan the changes and, when ``apply``, write them; an error result writes nothing."""
        listing = await asyncio.to_thread(self._directory.list_users)
        if not listing.is_success:
            return OperationResult.error(listing.status, listing.message or "the directory listing failed", listing.error_code)
        states = await self._people.identities_in(self._policy.idp, self._policy.tenant, max_items=self._policy.max_identities)
        if not states.is_success:
            return OperationResult.error(states.status, states.message or "the identity read failed", states.error_code)
        report = ImportReport(applied=apply)
        users = listing.data or []
        by_subject = {state.identity.subject: state for state in states.data or () if state.person_id is not None}
        plan = self._plan(users, by_subject, report)
        if apply:
            await self._apply(plan, by_subject, report)
        else:
            report.created = len(plan.creates)
            report.reactivated = len(plan.reactivations)
            planned = {user.provider_user_id: _planned_person_id(user) for user in plan.creates}
            report.refreshed = len(self._refreshes(plan, by_subject, planned, report))
        return OperationResult.success(data=report)

    def _plan(self, users: Sequence[DirectoryUser], states: dict[str, IdentityState], report: ImportReport) -> _Plan:
        plan = _Plan()
        report.listed = len(users)
        for user in users:
            if user.tenant_id is not None and user.tenant_id != self._policy.tenant:
                report.skipped_other_tenant += 1
                plan.out_of_scope.add(user.provider_user_id)
            elif user.is_guest:
                report.skipped_guest += 1
                plan.out_of_scope.add(user.provider_user_id)
            elif self._policy.is_non_human(user):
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
    ) -> list[tuple[DirectoryUser, Profile]]:
        """The active users with a person whose profile differs from the fingerprint their claim holds.

        A person created in this run (in a dry run, one it would create, under a stand-in id) holds
        the fingerprint of its profile without a manager, so a manager resolved in the same run is a
        refresh in both modes.
        """
        person_ids = {subject: state.person_id for subject, state in states.items() if state.person_id} | created
        changed: list[tuple[DirectoryUser, Profile]] = []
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
                changed.append((user, profile))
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
        for user, profile in self._refreshes(plan, states, created, report):
            refreshed = await self._people.refresh_profile(
                self._caller, self._identity(user), profile, fingerprint=fingerprint(profile)
            )
            if refreshed.is_success:
                if refreshed.data:
                    report.refreshed += 1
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
