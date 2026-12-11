"""Access Requests Pydantic HTTP boundary models.

These are the only models that cross the HTTP boundary (request bodies and
response shapes).  They are never returned from the service layer — the
service layer works exclusively with domain.py dataclasses.

Route handlers translate between these schemas and internal domain models.
"""

from pydantic import BaseModel, ConfigDict, Field

# Bounds on caller text (OWASP API4:2023): an email address is at most 254 characters (RFC 5321),
# a group slug is an email local part, at most 64; free text is held to what one Slack text block shows whole.
EMAIL_MAX = 254
KEY_MAX = 64
CODE_MAX = 32
REFERENCE_MAX = 128
TEXT_MAX = 3000

# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


class SubmitAccessRequestBody(BaseModel):
    """Body for POST /api/v1/access/requests."""

    model_config = ConfigDict(strict=True)

    platform: str = Field(..., max_length=KEY_MAX, description="Target platform key (e.g. 'aws').")
    group_slug: str = Field(
        ...,
        max_length=KEY_MAX,
        description=(
            "IDP group slug identifying the entitlement "
            "(e.g. 'sg-aws-scratch'). The entitlement token is derived "
            "server-side from this slug."
        ),
    )
    entitlement_type: str = Field(
        default="group", max_length=CODE_MAX, description="Entitlement classification. Defaults to 'group'."
    )
    actor_type: str = Field(
        default="self",
        max_length=CODE_MAX,
        description="'self' for self-service; 'delegated' for manager-submitted.",
    )
    request_type: str = Field(
        default="grant",
        max_length=CODE_MAX,
        description="'grant' to add access; 'revoke' to remove access.",
    )
    user_email: str | None = Field(
        default=None,
        max_length=EMAIL_MAX,
        description=(
            "Target user email. Required for delegated requests; defaults to the authenticated actor for self-service requests."
        ),
    )
    justification: str = Field(..., min_length=1, max_length=TEXT_MAX, description="Reason for the request.")
    ticket_id: str | None = Field(default=None, max_length=REFERENCE_MAX, description="Optional external ticket reference.")


class ApproveRequestBody(BaseModel):
    """Body for POST /api/v1/access/requests/{request_id}/approve."""

    model_config = ConfigDict(strict=True)

    comment: str = Field(default="", max_length=TEXT_MAX, description="Optional approver comment.")


class RejectRequestBody(BaseModel):
    """Body for POST /api/v1/access/requests/{request_id}/reject."""

    model_config = ConfigDict(strict=True)

    comment: str = Field(..., min_length=1, max_length=TEXT_MAX, description="Required reason for rejection.")


class CancelRequestBody(BaseModel):
    """Body for POST /api/v1/access/requests/{request_id}/cancel."""

    model_config = ConfigDict(strict=True)

    comment: str = Field(default="", max_length=TEXT_MAX, description="Optional cancellation comment.")


class RetryRequestBody(BaseModel):
    """Body for POST /api/v1/access/requests/{request_id}/retry."""

    model_config = ConfigDict(strict=True)

    comment: str = Field(default="", max_length=TEXT_MAX, description="Optional operator comment.")


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class ApprovalDecisionResponse(BaseModel):
    """Single approval or rejection decision in a response."""

    request_id: str
    actor_email: str
    decision: str
    comment: str
    decided_at: str  # ISO 8601


class AccessRequestStatusResponse(BaseModel):
    """Response for GET /api/v1/access/requests/{request_id}."""

    request_id: str
    user_email: str
    actor_email: str
    actor_type: str
    platform: str
    group_slug: str
    group_email: str
    provider_group_id: str
    entitlement_type: str
    entitlement_id: str
    request_type: str
    status: str
    justification: str
    resolved_approvers: list[str]
    ticket_id: str | None = None
    requested_at: str | None = None
    updated_at: str | None = None
    decisions: list[ApprovalDecisionResponse] = Field(
        default_factory=list,
        description=(
            "Approval decision history. This list is empty for cancel and retry "
            "operations when no new approval decision is created."
        ),
    )


class SubmitAccessRequestResponse(BaseModel):
    """Response for POST /api/v1/access/requests on successful submission."""

    request_id: str
    status: str
    message: str | None = Field(description="Optional note about the submission; null when the service returns none.")
