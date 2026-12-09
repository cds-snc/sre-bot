"""The control plane's HTTP binding: ``/api/v1/webhooks`` over ``WebhookAdmin`` (decisions/webhooks.md 5b).

Every route authenticates its caller through the Authenticator and requires ``webhooks.admin``
through the Authorizer; a refusal is raised as OperationFailed and the host renders the problem
(decisions/dependency-injection.md, decisions/authorization.md). Writes take the AuditCaller built
here from the actor and the forwarded client address. A single instance answers a strong ETag and
the same value in its ``etag`` field; If-Match is read as RFC 9110 13.1.1 (decisions/errors-and-http.md,
Conditional requests). No answer carries an instance's URL token.
"""

from datetime import datetime
from typing import Annotated, Any, NoReturn

import svcs
from fastapi import APIRouter, Body, Depends, Header, Path, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.webhooks.domain.admin import (
    DeliveryView,
    InstanceField,
    InstanceObservations,
    InstancePatch,
    InstanceRecord,
    RevisionMatch,
    revision_tag,
)
from capabilities.webhooks.domain.inbox import DeliveryOutcome, ItemKind, ItemState
from capabilities.webhooks.domain.kinds import AuthTier, InstanceState, Owner, TeamConversation
from capabilities.webhooks.interfaces import WebhookAdmin
from capabilities.webhooks.providers import build_webhook_admin
from contracts.http import IfMatch, OperationFailed, problem_responses, strong_etag
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorReference, Authenticator, Authorizer
from contracts.workplace import WorkplaceSystem

ADMIN_PERMISSION = "webhooks.admin"
TAG = "webhook-admin"

_bearer = HTTPBearer(auto_error=False)
_ETAG_HEADER = {"ETag": {"description": "The strong entity tag of the instance's revision.", "schema": {"type": "string"}}}
_IF_MATCH = "The instance's ETag as read; a list matches through any tag, and * matches any revision."


async def current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    services: svcs.fastapi.DepContainer,
) -> ActorReference:
    """The caller's actor, or a 401 problem with the RFC 6750 challenge."""
    if credentials is None:
        raise OperationFailed(
            OperationResult.error(OperationStatus.UNAUTHORIZED, "No bearer token", ErrorCode.CREDENTIALS_MISSING)
        )
    authenticator = await services.aget(Authenticator)
    result = await authenticator.authenticate(credentials.credentials)
    if not result.is_success or result.data is None:
        raise OperationFailed(result)
    return result.data


async def admin_actor(
    actor: Annotated[ActorReference, Depends(current_actor)], services: svcs.fastapi.DepContainer
) -> ActorReference:
    """The caller, once the Authorizer grants it ``webhooks.admin``; a 403 problem otherwise."""
    authorizer = await services.aget(Authorizer)
    decision = await authorizer.require(actor, ADMIN_PERMISSION)
    if not decision.is_success:
        raise OperationFailed(decision)
    return actor


def audit_caller(actor: Annotated[ActorReference, Depends(admin_actor)], request: Request) -> AuditCaller:
    """Who calls the control plane: the admitted actor on the API, from the forwarded client address."""
    return AuditCaller(actor=actor, surface=AuditSurface.API, source_address=request.client.host if request.client else None)


def get_webhook_admin(services: svcs.fastapi.DepContainer) -> WebhookAdmin:
    """The control plane on the request's service container."""
    return build_webhook_admin(services)


Admin = Annotated[WebhookAdmin, Depends(get_webhook_admin)]
Caller = Annotated[AuditCaller, Depends(audit_caller)]
InstanceRef = Annotated[str, Path(description="The instance's internal reference, never its URL token.")]
IfMatchHeader = Annotated[list[str] | None, Header(alias="If-Match", description=_IF_MATCH)]


class ConversationBody(BaseModel):
    """A team conversation in a configured workplace."""

    model_config = ConfigDict(extra="forbid")

    system: WorkplaceSystem = Field(description="The workplace system holding the conversation.")
    tenant: str = Field(description="The workspace or tenant id within the system.")
    conversation_id: str = Field(description="The conversation's id in that workspace.")


class OwnerBody(BaseModel):
    """The team that owns an instance and its team conversation."""

    model_config = ConfigDict(extra="forbid")

    team: str = Field(description="The owning team's identifier, never a person's address.")
    contact: ConversationBody = Field(description="The team's conversation, where the bot reaches the owner.")


class DestinationBody(BaseModel):
    """Where an instance posts."""

    system: WorkplaceSystem = Field(description="The workplace system posted to.")
    tenant: str = Field(description="The workspace or tenant id within the system.")
    conversation_id: str = Field(description="The conversation's id in that workspace.")
    triage: bool = Field(description="Whether triage consumers apply to the alerts posted there.")


class WebhookInstance(BaseModel):
    """One webhook instance as the control plane reads it."""

    instance_ref: str = Field(description="The instance's internal reference, used in every admin path.")
    revision: int = Field(description="The count of changes to what the instance holds.")
    etag: str = Field(description="The strong entity tag of this revision, as in the ETag header; send it back in If-Match.")
    name: str | None = Field(description="The instance's display name.")
    owner: OwnerBody | None = Field(description="The owning team, or null while the instance is unclaimed.")
    auth_tier: AuthTier | None = Field(description="How deliveries are authenticated; null when the stored value is unreadable.")
    protocol: str | None = Field(description="The wire protocol deliveries use.")
    sender_kinds: list[str] = Field(description="The sender kinds a delivery is matched against, in order.")
    destinations: list[DestinationBody] = Field(description="Where deliveries are posted.")
    state: InstanceState | None = Field(
        description="Whether the instance takes deliveries; null when the stored value is unreadable."
    )
    topic_arns: list[str] = Field(description="The SNS topics an aws_sns instance accepts.")
    unreadable: list[str] = Field(
        description="Fields whose stored value this release cannot read; any entry refuses every write."
    )


class WebhookListResponse(BaseModel):
    """One page of instances, in instance_ref order."""

    webhooks: list[WebhookInstance] = Field(description="The instances on this page.")
    next_page_token: str | None = Field(description="The token of the next page, or null on the last one.")


class ObservationsResponse(BaseModel):
    """What the legacy delivery route observed on an instance."""

    facts: dict[str, str] = Field(description="Each observed fact and the time it was first seen.")
    topic_arns: list[str] = Field(description="The SNS topics whose deliveries were verified.")


class DeliveryResponse(BaseModel):
    """One delivery as listed; never its payload."""

    id: str = Field(description="The delivery's id within the instance, as the replay path takes it.")
    received_at: datetime = Field(description="When the delivery was received.")
    kind: ItemKind = Field(description="What the delivery asked the bot to do.")
    state: ItemState = Field(description="Where the delivery is in its processing.")
    outcome: DeliveryOutcome | None = Field(description="Why it waits for a retry or ended undone, when it did.")
    attempts: int = Field(description="The processing attempts made so far.")


class DeliveryListResponse(BaseModel):
    """The instance's last deliveries, newest first."""

    deliveries: list[DeliveryResponse] = Field(description="The deliveries listed.")


class WriteRequest(BaseModel):
    """The optional body of a disable, an enable or a replay."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, description="Why the change is made, recorded in the audit trail.")


class InstanceUpdateRequest(BaseModel):
    """An update: the fields present are the ones written, and only they (a field mask)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, description="The new display name.")
    owner: OwnerBody | None = Field(default=None, description="The new owning team and its conversation.")
    protocol: str | None = Field(default=None, description="The new wire protocol.")
    sender_kinds: list[str] = Field(default_factory=list, description="The new sender kinds, in order.")
    topic_arns: list[str] = Field(default_factory=list, description="The new SNS topics of an aws_sns instance.")
    reason: str | None = Field(default=None, description="Why the change is made, recorded in the audit trail.")


# The statuses whose registered refusals carry a caller-safe message (400, 404, 409, 412, 422); a
# transient or server failure never shows its message.
_DETAILED_STATUSES = frozenset({OperationStatus.PERMANENT_ERROR, OperationStatus.NOT_FOUND})


def _fail(result: OperationResult[Any]) -> NoReturn:
    """Raise ``result`` as the route's problem; a registered code's message is a 4xx detail."""
    code = result.error_code
    registered = code is not None and code in ErrorCode.__members__
    detail = result.message if registered and result.status in _DETAILED_STATUSES else None
    raise OperationFailed(result, detail)


def _data[T](result: OperationResult[T]) -> T:
    if not result.is_success or result.data is None:
        _fail(result)
    return result.data


def _revision_match(if_match: list[str] | None) -> RevisionMatch | None:
    condition = IfMatch.parse(", ".join(if_match)) if if_match else None
    return None if condition is None else RevisionMatch.from_tags(condition.tags, any_revision=condition.any)


def _instance(record: InstanceRecord) -> WebhookInstance:
    owner = record.owner
    return WebhookInstance(
        instance_ref=record.instance_ref,
        revision=record.revision,
        etag=strong_etag(revision_tag(record.revision)),
        name=record.name,
        owner=None
        if owner is None
        else OwnerBody(
            team=owner.team,
            contact=ConversationBody(
                system=owner.contact.system, tenant=owner.contact.tenant, conversation_id=owner.contact.conversation_id
            ),
        ),
        auth_tier=record.auth_tier,
        protocol=record.protocol,
        sender_kinds=list(record.sender_kinds),
        destinations=[
            DestinationBody(system=d.system, tenant=d.tenant, conversation_id=d.conversation_id, triage=d.triage)
            for d in record.destinations
        ],
        state=record.state,
        topic_arns=list(record.topic_arns),
        unreadable=sorted(record.unreadable),
    )


def _single(result: OperationResult[InstanceRecord], response: Response) -> WebhookInstance:
    instance = _instance(_data(result))
    response.headers["ETag"] = instance.etag
    return instance


def _delivery(view: DeliveryView) -> DeliveryResponse:
    return DeliveryResponse(
        id=view.id, received_at=view.received_at, kind=view.kind, state=view.state, outcome=view.outcome, attempts=view.attempts
    )


def _patch(body: InstanceUpdateRequest) -> InstancePatch:
    masked = frozenset(InstanceField(name) for name in body.model_fields_set - {"reason"})
    if not masked:
        _fail(
            OperationResult.error(
                OperationStatus.PERMANENT_ERROR, "an update names at least one field", ErrorCode.INVALID_REQUEST
            )
        )
    try:
        owner = (
            None
            if body.owner is None
            else Owner(team=body.owner.team, contact=TeamConversation(**body.owner.contact.model_dump()))
        )
    except ValueError as error:
        _fail(OperationResult.error(OperationStatus.PERMANENT_ERROR, f"owner: {error}", ErrorCode.INVALID_REQUEST))
    return InstancePatch(
        fields=masked,
        owner=owner,
        name=body.name,
        protocol=body.protocol,
        sender_kinds=tuple(body.sender_kinds),
        topic_arns=tuple(body.topic_arns),
    )


router = APIRouter(
    prefix="/api/v1/webhooks",
    tags=[TAG],
    dependencies=[Depends(admin_actor)],
    responses=problem_responses(401, 403, 502, 503),
)


@router.get(
    "",
    summary="List webhook instances",
    description="One page of instances in instance_ref order; pass next_page_token back as page_token for the next.",
    responses=problem_responses(400),
)
async def list_webhooks(
    admin: Admin,
    page_size: Annotated[int | None, Query(description="Instances on the page; the configured default when absent.")] = None,
    page_token: Annotated[str | None, Query(description="The next_page_token of the previous page.")] = None,
) -> WebhookListResponse:
    """One page of instances."""
    page = _data(await admin.list_instances(page_size, page_token))
    return WebhookListResponse(webhooks=[_instance(record) for record in page.records], next_page_token=page.next_page_token)


@router.get(
    "/{instance_ref}",
    summary="Read a webhook instance",
    description="The instance and its ETag; send the ETag in If-Match to update it.",
    responses={200: {"headers": _ETAG_HEADER}, **problem_responses(404)},
)
async def get_webhook(instance_ref: InstanceRef, admin: Admin, response: Response) -> WebhookInstance:
    """One instance with its ETag."""
    return _single(await admin.get(instance_ref), response)


@router.get(
    "/{instance_ref}/observations",
    summary="Read what deliveries showed",
    description="Each fact the legacy delivery route observed on the instance, and the verified SNS topics.",
    responses=problem_responses(404),
)
async def get_observations(instance_ref: InstanceRef, admin: Admin) -> ObservationsResponse:
    """The instance's observations."""
    observed: InstanceObservations = _data(await admin.observations(instance_ref))
    return ObservationsResponse(facts=dict(observed.facts), topic_arns=list(observed.topic_arns))


@router.patch(
    "/{instance_ref}",
    summary="Update a webhook instance",
    description=(
        "Writes the fields present in the body and only those. If-Match is required: 428 without it, "
        "412 when the instance changed since it was read."
    ),
    responses={200: {"headers": _ETAG_HEADER}, **problem_responses(400, 404, 409, 412, 428)},
)
async def update_webhook(
    instance_ref: InstanceRef,
    body: InstanceUpdateRequest,
    admin: Admin,
    caller: Caller,
    response: Response,
    if_match: IfMatchHeader = None,
) -> WebhookInstance:
    """Write the fields present."""
    result = await admin.update(caller, instance_ref, _patch(body), if_match=_revision_match(if_match), reason=body.reason)
    return _single(result, response)


@router.post(
    "/{instance_ref}/disable",
    summary="Disable a webhook instance",
    description="The instance stops taking deliveries and answers 404 to them. If-Match is checked when sent.",
    responses={200: {"headers": _ETAG_HEADER}, **problem_responses(404, 409, 412)},
)
async def disable_webhook(
    instance_ref: InstanceRef,
    admin: Admin,
    caller: Caller,
    response: Response,
    if_match: IfMatchHeader = None,
    body: Annotated[WriteRequest | None, Body()] = None,
) -> WebhookInstance:
    """Write state disabled."""
    reason = body.reason if body else None
    return _single(await admin.disable(caller, instance_ref, if_match=_revision_match(if_match), reason=reason), response)


@router.post(
    "/{instance_ref}/enable",
    summary="Enable a webhook instance",
    description="The instance takes deliveries again. If-Match is checked when sent.",
    responses={200: {"headers": _ETAG_HEADER}, **problem_responses(404, 409, 412)},
)
async def enable_webhook(
    instance_ref: InstanceRef,
    admin: Admin,
    caller: Caller,
    response: Response,
    if_match: IfMatchHeader = None,
    body: Annotated[WriteRequest | None, Body()] = None,
) -> WebhookInstance:
    """Write state active."""
    reason = body.reason if body else None
    return _single(await admin.enable(caller, instance_ref, if_match=_revision_match(if_match), reason=reason), response)


@router.get(
    "/{instance_ref}/deliveries",
    summary="List an instance's deliveries",
    description="The last deliveries, newest first, without their payload.",
    responses=problem_responses(400, 404),
)
async def list_deliveries(
    instance_ref: InstanceRef,
    admin: Admin,
    limit: Annotated[int | None, Query(description="Deliveries listed; the configured default when absent.")] = None,
) -> DeliveryListResponse:
    """The last deliveries."""
    views = _data(await admin.deliveries(instance_ref, limit))
    return DeliveryListResponse(deliveries=[_delivery(view) for view in views])


@router.post(
    "/{instance_ref}/deliveries/{delivery_id}/replay",
    summary="Replay a delivery",
    description="Makes a dead or render_failed delivery due now, its attempts reset and its finished targets kept.",
    responses=problem_responses(404, 409),
)
async def replay_delivery(
    instance_ref: InstanceRef,
    delivery_id: Annotated[str, Path(description="The delivery's id as the delivery list gives it.")],
    admin: Admin,
    caller: Caller,
    body: Annotated[WriteRequest | None, Body()] = None,
) -> DeliveryResponse:
    """Replay one delivery."""
    reason = body.reason if body else None
    return _delivery(_data(await admin.replay(caller, instance_ref, delivery_id, reason=reason)))
