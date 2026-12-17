"""``/api/v1/oncall``: swaps and declared time off of the self-managed rotations, over ``RotationDesk``.

Every route authenticates its caller and requires ``oncall.rotation.manage`` (decisions/authorization.md);
people are named by their Slack user id in the configured workspace. A swap is named by its rotation
and its shift's local start date, so PUT creates or replaces it; on the shift in progress it applies
from the time it is made, and removing it is refused (swap back instead, decisions/oncall.md). Time off
is a person's, read by every rotation they are on, so it has its own collection.

Writes follow decisions/errors-and-http.md: a single item answers a strong ETag and the same value in
its ``etag`` field; ``If-Match`` is optional, false is 412, and a write that named no version and lost
its guard is 409. A refusal for every caller (a past shift, someone off the roster) is 409. A 4xx
``detail`` is this module's English caller text, chosen by the refusal's code or the status, never the
result's operator message (decisions/errors-and-http.md: problem text is English protocol text).
"""

from datetime import date, datetime
from typing import Annotated, Any, NoReturn, Self

import svcs
from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, model_validator

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.managed_content.api import ItemVersion
from capabilities.oncall.api import (
    MANAGE_PERMISSION,
    PersonKey,
    RotationDesk,
    RotationOverride,
    RotationRefusal,
    TimeOff,
    VersionCondition,
    build_rotation_desk,
)
from contracts.http import IfMatch, OperationFailed, problem_responses, strong_etag
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorReference, Authenticator, Authorizer

TAG = "oncall"
_SLACK_USER = r"^[UW][A-Z0-9]{2,}$"

_bearer = HTTPBearer(auto_error=False)
# Caller-facing problem detail per refusal code; Slack words the same refusals from its catalogue.
_REFUSAL_DETAIL: dict[RotationRefusal, str] = {
    RotationRefusal.NO_SUCH_SHIFT: "No shift of this rotation starts on that day.",
    RotationRefusal.SHIFT_OVER: "The shift is over; a past shift never changes.",
    RotationRefusal.SWAP_BACK_INSTEAD: (
        "The shift has started: swap it back to the scheduled member instead of removing the swap."
    ),
    RotationRefusal.SHIFT_MISMATCH: "The swap's shift does not match the shift in the path.",
    RotationRefusal.NOT_ON_ROTATION: "The substitute is not on this rotation.",
    RotationRefusal.WHOLE_SHIFT: "A future shift is swapped whole.",
    RotationRefusal.FROM_NOW: "A swap of the shift in progress applies from the time it is made.",
    RotationRefusal.MEMBER_ON_NO_ROTATION: "The member is on no rotation.",
    RotationRefusal.TIME_OFF_ENDED: "The time off has already ended.",
}
_CODE_DETAIL: dict[str, str] = {
    ErrorCode.NOT_FOUND: "No such rotation, swap or time off.",
    ErrorCode.WRITE_CONFLICT: "The item changed while it was being written; read it again and retry.",
    ErrorCode.PRECONDITION_FAILED: "The item no longer matches If-Match; read it again for its current ETag.",
}
_ETAG_HEADER = {"ETag": {"description": "The strong entity tag of the item's version.", "schema": {"type": "string"}}}
_IF_MATCH = "The item's ETag as read; a list matches through any tag, * matches any live version. Optional."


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


async def manager_actor(
    actor: Annotated[ActorReference, Depends(current_actor)], services: svcs.fastapi.DepContainer
) -> ActorReference:
    """The caller, once the Authorizer grants it ``oncall.rotation.manage``; a 403 problem otherwise."""
    authorizer = await services.aget(Authorizer)
    decision = await authorizer.require(actor, MANAGE_PERMISSION)
    if not decision.is_success:
        raise OperationFailed(decision)
    return actor


def audit_caller(actor: Annotated[ActorReference, Depends(manager_actor)], request: Request) -> AuditCaller:
    """Who calls: the admitted actor on the API, from the forwarded client address."""
    return AuditCaller(actor=actor, surface=AuditSurface.API, source_address=request.client.host if request.client else None)


def get_rotation_desk(services: svcs.fastapi.DepContainer) -> RotationDesk:
    """The swap and time-off requests on the request's service container."""
    return build_rotation_desk(services)


Desk = Annotated[RotationDesk, Depends(get_rotation_desk)]
Caller = Annotated[AuditCaller, Depends(audit_caller)]
Handle = Annotated[str, Path(description="The rotation's handle, its Slack usergroup handle.")]
ShiftDay = Annotated[date, Path(description="The local date the shift starts on, in the rotation's zone.")]
IfMatchHeader = Annotated[list[str] | None, Header(alias="If-Match", description=_IF_MATCH)]


class PersonBody(BaseModel):
    """A person as the rotation records hold them: their Slack workspace and user id."""

    issuer: str = Field(description="slack: and the person's Slack team id.")
    subject: str = Field(description="The person's Slack user id.")


class HandoverBody(BaseModel):
    """From ``at`` (absent: the shift's start) the person holds the shift."""

    at: datetime | None = Field(description="When the handover takes effect; null for the shift's start.")
    person: PersonBody = Field(description="Who holds the shift from then on.")


class SwapResponse(BaseModel):
    """One shift's swap."""

    rotation: str = Field(description="The rotation's handle.")
    shift: date = Field(description="The local date the shift starts on.")
    handovers: list[HandoverBody] = Field(description="Who holds the shift, in time order; the part already worked is kept.")
    version: int = Field(description="The swap's version, written back through If-Match.")
    etag: str = Field(description="The swap's strong ETag, the same value as the ETag header.")


class SwapListResponse(BaseModel):
    """A rotation's live swaps."""

    swaps: list[SwapResponse] = Field(description="The live swaps, by shift date.")


class SwapRequest(BaseModel):
    """Who takes the shift."""

    model_config = ConfigDict(extra="forbid")

    substitute: str = Field(pattern=_SLACK_USER, description="The Slack user id of a member of the rotation.")
    reason: str | None = Field(default=None, max_length=500, description="Why, for the audit record; never shown in Slack.")


class TimeOffResponse(BaseModel):
    """One declared time off; no reason is held."""

    id: str = Field(description="The time off's id.")
    member: PersonBody = Field(description="Who is away.")
    first_day: date = Field(description="The first day away.")
    last_day: date = Field(description="The last day away, included.")
    version: int = Field(description="The item's version, written back through If-Match.")
    etag: str = Field(description="The item's strong ETag, the same value as the ETag header.")


class TimeOffListResponse(BaseModel):
    """Declared time off."""

    time_off: list[TimeOffResponse] = Field(description="The live time off, in no particular order.")


class TimeOffRequest(BaseModel):
    """A member away for a range of days, both included."""

    model_config = ConfigDict(extra="forbid")

    member: str = Field(pattern=_SLACK_USER, description="The Slack user id of a member of at least one rotation.")
    first_day: date = Field(description="The first day away.")
    last_day: date = Field(description="The last day away, included.")
    reason: str | None = Field(default=None, max_length=500, description="Why, for the audit record; never shown in Slack.")

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.last_day < self.first_day:
            raise ValueError("last_day must not be before first_day")
        return self


router = APIRouter(
    prefix="/api/v1/oncall",
    tags=[TAG],
    dependencies=[Depends(manager_actor)],
    responses=problem_responses(401, 403, 502, 503),
)


@router.get(
    "/rotations/{handle}/overrides",
    summary="List a rotation's swaps",
    description="The live swaps of the rotation's shifts, each with its version and ETag.",
    responses=problem_responses(404),
)
async def list_swaps(handle: Handle, desk: Desk) -> SwapListResponse:
    """The rotation's live swaps."""
    listed = _data(await desk.admin.list_swaps(handle))
    return SwapListResponse(swaps=[_swap(version) for version in listed if version.item is not None])


@router.put(
    "/rotations/{handle}/overrides/{shift}",
    summary="Swap a shift",
    description=(
        "Put a rotation member on the shift starting on the given local date. A future shift is swapped whole; on the "
        "shift in progress the swap applies from now and the part already worked keeps its member."
    ),
    responses={200: {"headers": _ETAG_HEADER}, **problem_responses(400, 404, 409, 412, 422)},
)
async def put_swap(
    handle: Handle,
    shift: ShiftDay,
    body: SwapRequest,
    desk: Desk,
    caller: Caller,
    response: Response,
    if_match: IfMatchHeader = None,
) -> SwapResponse:
    """Create or replace the shift's swap."""
    done = _data(await desk.swap(caller, handle, shift, body.substitute, condition=_condition(if_match), reason=body.reason))
    swap = _swap(done.version)
    response.headers["ETag"] = swap.etag
    return swap


@router.delete(
    "/rotations/{handle}/overrides/{shift}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a future shift's swap",
    description="The shift goes back to its scheduled member. A shift in progress is swapped back instead (409).",
    responses=problem_responses(404, 409, 412),
)
async def delete_swap(handle: Handle, shift: ShiftDay, desk: Desk, caller: Caller, if_match: IfMatchHeader = None) -> None:
    """Remove the swap of a shift that has not started."""
    _data(await desk.cancel(caller, handle, shift, condition=_condition(if_match)))


@router.get(
    "/time-off",
    summary="List declared time off",
    description="Every member's live time off, or one member's.",
    responses=problem_responses(400),
)
async def list_time_off(
    desk: Desk,
    member: Annotated[str | None, Query(pattern=_SLACK_USER, description="Only this Slack user's time off.")] = None,
) -> TimeOffListResponse:
    """Declared time off."""
    listed = _data(await desk.list_time_off(member))
    return TimeOffListResponse(time_off=[_time_off(version) for version in listed if version.item is not None])


@router.post(
    "/time-off",
    status_code=status.HTTP_201_CREATED,
    summary="Declare time off",
    description="Record a member away for a range of days, both included. It never changes who is on a shift.",
    responses={201: {"headers": _ETAG_HEADER}, **problem_responses(400, 409, 422)},
)
async def post_time_off(body: TimeOffRequest, desk: Desk, caller: Caller, response: Response) -> TimeOffResponse:
    """Declare time off under a new id."""
    item = _time_off(_data(await desk.add_time_off(caller, body.member, body.first_day, body.last_day, reason=body.reason)))
    response.headers["ETag"] = item.etag
    return item


@router.delete(
    "/time-off/{time_off_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove declared time off",
    description="Remove one declared time off by its id.",
    responses=problem_responses(404, 409, 412),
)
async def delete_time_off(
    time_off_id: Annotated[str, Path(description="The time off's id.")],
    desk: Desk,
    caller: Caller,
    if_match: IfMatchHeader = None,
) -> None:
    """Remove one time off."""
    _data(await desk.remove_time_off(caller, time_off_id, condition=_condition(if_match)))


def _condition(if_match: list[str] | None) -> VersionCondition | None:
    """The versions an If-Match accepts; a tag that is not a version this API issued matches nothing."""
    parsed = IfMatch.parse(", ".join(if_match)) if if_match else None
    if parsed is None:
        return None
    return VersionCondition(any=parsed.any, versions=frozenset(int(tag) for tag in parsed.tags if tag.isdigit()))


def _fail(result: OperationResult[Any]) -> NoReturn:
    """Raise ``result`` as the route's problem, with this module's caller text as a 4xx detail."""
    refusal = RotationRefusal.of(result.message) if result.error_code == ErrorCode.INVALID_STATE else None
    if refusal is not None:
        raise OperationFailed(result, _REFUSAL_DETAIL[refusal])
    raise OperationFailed(result, None if result.error_code is None else _CODE_DETAIL.get(result.error_code))


def _data[T](result: OperationResult[T]) -> T:
    if not result.is_success or result.data is None:
        _fail(result)
    return result.data


def _person(key: PersonKey) -> PersonBody:
    return PersonBody(issuer=key.issuer, subject=key.subject)


def _swap(version: ItemVersion[RotationOverride]) -> SwapResponse:
    item = version.item
    if item is None:
        raise ValueError("a deleted swap has no body")
    return SwapResponse(
        rotation=version.key.scope,
        shift=item.shift,
        handovers=[HandoverBody(at=handover.at, person=_person(handover.to)) for handover in item.handovers],
        version=version.version,
        etag=strong_etag(str(version.version)),
    )


def _time_off(version: ItemVersion[TimeOff]) -> TimeOffResponse:
    item = version.item
    if item is None:
        raise ValueError("a deleted time off has no body")
    return TimeOffResponse(
        id=version.key.item_id,
        member=_person(item.member),
        first_day=item.first_day,
        last_day=item.last_day,
        version=version.version,
        etag=strong_etag(str(version.version)),
    )
