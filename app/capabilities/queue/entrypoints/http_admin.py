"""The queue's operator control plane: ``/api/v1/admin/queue`` over the dead-letter redrive.

Every route authenticates its caller through the Authenticator and requires ``queue.admin``
through the Authorizer; a refusal is raised as OperationFailed and the host renders the problem
(decisions/authorization.md). Each attempt that reaches the redrive is recorded in the audit
trail, refused or applied (decisions/reliability.md: replay is an authenticated, audited action).
"""

import asyncio
from datetime import UTC, datetime
from typing import Annotated, Any

import svcs
from fastapi import APIRouter, Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from capabilities.audit.api import (
    AuditCaller,
    AuditEvent,
    AuditOutcome,
    AuditSurface,
    AuditTarget,
    AuditTrail,
    build_audit_trail,
)
from capabilities.queue.api import ADMIN_PERMISSION
from contracts.http import OperationFailed, problem_responses
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.queue import DeadLetterRedrive
from contracts.security import ActorReference, Authenticator, Authorizer

TAG = "queue-admin"
REDRIVE_ACTION = "queue.dead_letter.redrive"
_TARGET = AuditTarget(kind="dead_letter_queue", id="work")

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
    authenticator = await services.aget(Authenticator)
    result = await authenticator.authenticate(credentials.credentials)
    if not result.is_success or result.data is None:
        raise OperationFailed(result)
    return result.data


async def admin_actor(
    actor: Annotated[ActorReference, Depends(current_actor)], services: svcs.fastapi.DepContainer
) -> ActorReference:
    """The caller, once the Authorizer grants it ``queue.admin``; a 403 problem otherwise."""
    authorizer = await services.aget(Authorizer)
    decision = await authorizer.require(actor, ADMIN_PERMISSION)
    if not decision.is_success:
        raise OperationFailed(decision)
    return actor


def audit_caller(actor: Annotated[ActorReference, Depends(admin_actor)], request: Request) -> AuditCaller:
    """Who calls the control plane: the admitted actor on the API, from the forwarded client address."""
    return AuditCaller(actor=actor, surface=AuditSurface.API, source_address=request.client.host if request.client else None)


def get_audit_trail(services: svcs.fastapi.DepContainer) -> AuditTrail:
    """The audit trail on the request's service container."""
    return build_audit_trail(services)


async def get_redrive(services: svcs.fastapi.DepContainer) -> DeadLetterRedrive:
    """The dead-letter redrive registered by the host."""
    return await services.aget(DeadLetterRedrive)


Caller = Annotated[AuditCaller, Depends(audit_caller)]
Trail = Annotated[AuditTrail, Depends(get_audit_trail)]
Redrive = Annotated[DeadLetterRedrive, Depends(get_redrive)]


class RedriveAccepted(BaseModel):
    """A started move of the dead letters back to the work queue."""

    model_config = ConfigDict(frozen=True)

    task_handle: str = Field(description="The SQS move task's handle, for following or cancelling it in AWS.")


router = APIRouter(
    prefix="/api/v1/admin/queue",
    tags=[TAG],
    dependencies=[Depends(admin_actor)],
    responses=problem_responses(401, 403, 502, 503),
)


@router.post(
    "/redrive",
    summary="Replay the dead-letter queue",
    description=(
        "Start moving every message in the work queue's dead-letter queue back to the work queue. "
        "Handlers are idempotent, so a message already handled is deleted on arrival. Requires queue.admin; "
        "the attempt is audited."
    ),
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RedriveAccepted,
    responses=problem_responses(400, 409),
)
async def start_redrive(caller: Caller, trail: Trail, redrive: Redrive) -> RedriveAccepted:
    """Start the redrive and record the attempt."""
    result = await asyncio.to_thread(redrive.start)
    await trail.record(_event(caller, result))
    if not result.is_success or result.data is None:
        detail = result.message if result.error_code == ErrorCode.INVALID_STATE else None
        raise OperationFailed(result, detail)
    return RedriveAccepted(task_handle=result.data.task_handle)


def _event(caller: AuditCaller, result: OperationResult[Any]) -> AuditEvent:
    if result.is_success:
        outcome, code = AuditOutcome.APPLIED, None
    else:
        refused = result.status is OperationStatus.PERMANENT_ERROR
        outcome = AuditOutcome.REFUSED if refused else AuditOutcome.FAILED
        # An adapter's raw code is not a registered one; the audit event records the fallback and
        # the reason keeps the adapter's message.
        error_code = result.error_code
        if error_code is not None and error_code in ErrorCode.__members__:
            code = ErrorCode(error_code)
        else:
            code = ErrorCode.UNEXPECTED_ERROR
    return AuditEvent(
        actor=caller.actor,
        action=REDRIVE_ACTION,
        target=_TARGET,
        outcome=outcome,
        surface=caller.surface,
        occurred_at=datetime.now(UTC),
        error_code=code,
        reason=None if result.is_success else result.message,
        source_address=caller.source_address,
    )
