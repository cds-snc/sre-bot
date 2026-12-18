"""The incident read API: ``GET /api/v1/incidents`` and ``GET /api/v1/incidents/{incident_id}``.

Every route authenticates its caller through the Authenticator and requires ``incident.read`` through
the Authorizer; a refusal is raised as OperationFailed and the host renders the problem
(decisions/dependency-injection.md, decisions/authorization.md). A security incident also needs
``incident.read_restricted``, or membership of the incident, both checked by the read service on the
incident itself: without either the incident answers the same 404 as one that does not exist
(decisions/errors-and-http.md, decisions/incident-coordination.md). A caller is a member only once
they resolve to a person, which an HTTP caller does not yet, so membership opens nothing here until
the entry point resolves its callers.

A single incident's answer names its roles and members as person references: a person id with a
link status, never a platform user id, an email or a name (decisions/people-and-accounts.md).
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any, Literal, NoReturn

import svcs
from fastapi import APIRouter, Depends, Path, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from capabilities.people.api import Person
from contracts.http import OperationFailed, problem_responses
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.records import RecordStore
from contracts.security import ActorReference, Authenticator, Authorizer
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import Incident, IncidentStore, ResourceReference, build_incident_store, build_member_store
from features.incident.response import providers
from features.incident.response.service.members import DECLARER, IncidentMembers, RoleHolder, Roster
from features.incident.response.service.read import MemberCheck, PageSizes, RestrictedCheck, get_visible, list_visible
from features.incident.response.settings import get_incident_response_settings

READ_PERMISSION = "incident.read"
READ_RESTRICTED_PERMISSION = "incident.read_restricted"
TAG = "incidents"

_INCIDENT_ID_MAX_LENGTH = 128
_NOT_FOUND_DETAIL = "No such incident."

_bearer = HTTPBearer(auto_error=False)


async def current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    services: svcs.fastapi.DepContainer,
) -> ActorReference:
    """The caller's actor, or a 401 problem with the RFC 6750 challenge."""
    if credentials is None:
        raise OperationFailed(
            OperationResult.error(OperationStatus.UNAUTHORIZED, "No bearer token", ErrorCode.CREDENTIALS_MISSING)
        )
    result = await (await services.aget(Authenticator)).authenticate(credentials.credentials)
    if not result.is_success or result.data is None:
        raise OperationFailed(result)
    return result.data


async def reading_actor(
    actor: Annotated[ActorReference, Depends(current_actor)], services: svcs.fastapi.DepContainer
) -> ActorReference:
    """The caller, once the Authorizer grants it ``incident.read``; a 403 problem otherwise."""
    decision = await (await services.aget(Authorizer)).require(actor, READ_PERMISSION)
    if not decision.is_success:
        raise OperationFailed(decision)
    return actor


def restricted_check(
    actor: Annotated[ActorReference, Depends(reading_actor)], services: svcs.fastapi.DepContainer
) -> RestrictedCheck:
    """Ask, when called, whether the caller holds ``incident.read_restricted``; a failed check is a no."""

    async def may_read_restricted() -> bool:
        return (await (await services.aget(Authorizer)).require(actor, READ_RESTRICTED_PERMISSION)).is_success

    return may_read_restricted


async def get_incident_store(services: svcs.fastapi.DepContainer) -> IncidentStore:
    """The incident store on the request's service container."""
    return build_incident_store(
        await services.aget(RecordStore), await services.aget(ConfiguredSystems), get_incident_core_settings()
    )


async def get_incident_members(services: svcs.fastapi.DepContainer) -> IncidentMembers:
    """The incident members on the request's service container: people, the member store and the configured switch."""
    records = await services.aget(RecordStore)
    systems = await services.aget(ConfiguredSystems)
    return IncidentMembers(
        providers.people(services),
        build_member_store(records, get_incident_core_settings()),
        slack_tenant=systems.tenants().get(WorkplaceSystem.SLACK),
        enabled=get_incident_response_settings().members_enabled,
    )


Members = Annotated[IncidentMembers, Depends(get_incident_members)]


def member_check(actor: Annotated[ActorReference, Depends(reading_actor)], members: Members) -> MemberCheck:
    """Ask, per security incident, whether the caller is a member; the caller is resolved to a person once, when first needed."""
    resolved: list[Person | None] = []

    async def is_member(incident: Incident) -> bool:
        if not members.enabled:
            return False
        if not resolved:
            found = await members.caller(actor)
            resolved.append(found.data if found.is_success else None)
        return await members.is_member(incident, resolved[0])

    return is_member


def page_sizes() -> PageSizes:
    """The listing's default and largest page, read now."""
    settings = get_incident_response_settings()
    return PageSizes(default=settings.api_page_size_default, maximum=settings.api_page_size_max)


Incidents = Annotated[IncidentStore, Depends(get_incident_store)]
MayReadRestricted = Annotated[RestrictedCheck, Depends(restricted_check)]
IsMember = Annotated[MemberCheck, Depends(member_check)]


class ResourceResponse(BaseModel):
    """A resource of the incident, held by a workplace or external system."""

    system: WorkplaceSystem = Field(description="The system holding the resource.")
    tenant: str = Field(description="The workspace or tenant id within the system.")
    id: str = Field(description="The resource's id in that system.")
    url: str | None = Field(description="A link to the resource, or null when none was recorded.")


class IncidentResponse(BaseModel):
    """One incident as the API reads it."""

    id: str = Field(description="The incident's id.")
    title: str = Field(description="Short name of the incident.")
    status: str = Field(
        description="Code of the incident's status: open, in_progress, ready_to_be_reviewed, reviewed or closed. "
        "Show a code you do not know as unknown, never as resolved."
    )
    severity: str | None = Field(
        description="Code of the severity, sev0 the most severe; null when it was not rated, unknown when a "
        "severity is recorded but cannot be read. Show a code you do not know as unknown: codes may be added."
    )
    security_incident: bool = Field(description="Whether it is a security incident.")
    product: str | None = Field(description="The affected product, or null when not recorded.")
    declared_at: datetime = Field(description="When it was declared.")
    detected_at: datetime | None = Field(description="When the problem was detected, or null.")
    impact_started_at: datetime | None = Field(description="When user impact started, or null.")
    impact_ended_at: datetime | None = Field(description="When user impact ended, or null.")
    conversation: ResourceResponse | None = Field(description="The incident's conversation, or null when it has none.")
    report: ResourceResponse | None = Field(description="The incident report, or null when it has none.")
    video_call: ResourceResponse | None = Field(description="The incident's video call, or null when it has none.")
    postmortem_meeting: ResourceResponse | None = Field(description="The postmortem meeting, or null when none is booked.")
    external_case: ResourceResponse | None = Field(description="The case in an external system, or null when there is none.")


class PersonReferenceResponse(BaseModel):
    """A person named by the incident, as a reference only: their person id, or why there is none."""

    status: Literal["linked", "unlinked", "unavailable"] = Field(
        description="linked: person_id names the person; unlinked: the account holding it is linked to no person; "
        "unavailable: who holds it could not be read just now."
    )
    person_id: str | None = Field(description="The person's id when linked, otherwise null.")


class IncidentRolesResponse(BaseModel):
    """Who holds each incident role and who declared the incident; null when a role is not held."""

    incident_commander: PersonReferenceResponse | None = Field(description="The incident commander, or null.")
    operations_lead: PersonReferenceResponse | None = Field(description="The operations lead, or null.")
    communications_lead: PersonReferenceResponse | None = Field(description="The communications lead, or null.")
    policy_lead: PersonReferenceResponse | None = Field(description="The policy lead, or null.")
    postmortem_owner: PersonReferenceResponse | None = Field(description="The postmortem owner, or null.")
    declared_by: PersonReferenceResponse | None = Field(description="Who declared the incident.")


class MemberResponse(BaseModel):
    """One member of the incident: a person who holds a role on it or was added to it."""

    person_id: str = Field(description="The member's person id.")
    roles: Sequence[str] = Field(
        description="The roles they hold: incident_commander, operations_lead, communications_lead, policy_lead, "
        "postmortem_owner, and declared_by for who declared it; empty for a member added by hand only."
    )
    added: bool = Field(description="Whether they were added to the incident by hand.")


class IncidentDetailResponse(IncidentResponse):
    """One incident with its roles and members."""

    roles: IncidentRolesResponse = Field(description="The incident's roles as person references.")
    members: Sequence[MemberResponse] = Field(
        description="The incident's members by person id; empty while incident membership is not switched on."
    )


class IncidentListResponse(BaseModel):
    """One page of open incidents, most recently opened first."""

    incidents: Sequence[IncidentResponse] = Field(description="The incidents on this page.")
    next_page_token: str | None = Field(description="The token of the next page, or null on the last one.")


def _fail(result: OperationResult[Any]) -> NoReturn:
    """Raise ``result`` as the route's problem, with a detail only for what the caller can act on."""
    if result.status is OperationStatus.NOT_FOUND:
        raise OperationFailed(result, _NOT_FOUND_DETAIL)
    raise OperationFailed(result, result.message if result.error_code == ErrorCode.INVALID_REQUEST else None)


def _data[T](result: OperationResult[T]) -> T:
    if not result.is_success or result.data is None:
        _fail(result)
    return result.data


def _resource(reference: ResourceReference | None) -> ResourceResponse | None:
    if reference is None:
        return None
    return ResourceResponse(system=reference.system, tenant=reference.tenant, id=reference.vendor_id, url=reference.url)


def _severity(incident: Incident) -> str | None:
    if incident.severity is not None:
        return incident.severity.name.lower()
    return "unknown" if incident.severity_unknown else None


def _incident(incident: Incident) -> IncidentResponse:
    return IncidentResponse(
        id=incident.id,
        title=incident.title,
        status=incident.status.name.lower(),
        severity=_severity(incident),
        security_incident=incident.security_incident,
        product=incident.product,
        declared_at=incident.declared_at,
        detected_at=incident.detected_at,
        impact_started_at=incident.impact_started_at,
        impact_ended_at=incident.impact_ended_at,
        conversation=_resource(incident.conversation),
        report=_resource(incident.report),
        video_call=_resource(incident.video_call),
        postmortem_meeting=_resource(incident.postmortem_meeting),
        external_case=_resource(incident.external_case),
    )


def _holder(holder: RoleHolder | None) -> PersonReferenceResponse | None:
    if holder is None:
        return None
    return PersonReferenceResponse(status=holder.status.value, person_id=holder.person_id)


def _detail(incident: Incident, roster: Roster) -> IncidentDetailResponse:
    roles = IncidentRolesResponse(
        incident_commander=_holder(roster.roles.get("incident_commander")),
        operations_lead=_holder(roster.roles.get("operations_lead")),
        communications_lead=_holder(roster.roles.get("communications_lead")),
        policy_lead=_holder(roster.roles.get("policy_lead")),
        postmortem_owner=_holder(roster.roles.get("postmortem_owner")),
        declared_by=_holder(roster.roles.get(DECLARER)),
    )
    members = [MemberResponse(person_id=m.person_id, roles=list(m.roles), added=m.added) for m in roster.members]
    return IncidentDetailResponse(**_incident(incident).model_dump(), roles=roles, members=members)


router = APIRouter(
    prefix="/api/v1/incidents",
    tags=[TAG],
    dependencies=[Depends(reading_actor)],
    responses=problem_responses(401, 403, 500, 502, 503),
)


@router.get(
    "",
    summary="List open incidents",
    description=(
        "One page of the open incidents the caller may see, most recently opened first; "
        "pass next_page_token back as page_token for the next."
    ),
    responses=problem_responses(400),
)
async def list_incidents(
    incidents: Incidents,
    may_read_restricted: MayReadRestricted,
    is_member: IsMember,
    sizes: Annotated[PageSizes, Depends(page_sizes)],
    page_size: Annotated[int | None, Query(description="Incidents on the page; the configured default when absent.")] = None,
    page_token: Annotated[str | None, Query(description="The next_page_token of the previous page.")] = None,
) -> IncidentListResponse:
    """One page of open incidents."""
    page = _data(
        await list_visible(incidents, may_read_restricted, sizes, page_size=page_size, page_token=page_token, is_member=is_member)
    )
    return IncidentListResponse(
        incidents=[_incident(incident) for incident in page.incidents], next_page_token=page.next_page_token
    )


@router.get(
    "/{incident_id}",
    summary="Read an incident",
    description=(
        "The incident, open or closed, with its roles and members as person references. "
        "An incident the caller may not see answers the same 404 as one that does not exist."
    ),
    responses=problem_responses(404),
)
async def get_incident(
    incident_id: Annotated[str, Path(description="The incident's id.", max_length=_INCIDENT_ID_MAX_LENGTH)],
    incidents: Incidents,
    may_read_restricted: MayReadRestricted,
    is_member: IsMember,
    members: Members,
) -> IncidentDetailResponse:
    """One incident, its roles and its members."""
    incident = _data(await get_visible(incidents, incident_id, may_read_restricted, is_member=is_member))
    return _detail(incident, _data(await members.roster(incident)))
