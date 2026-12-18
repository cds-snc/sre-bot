"""Security contract: the caller's actor reference, its authentication, the permissions it may be granted, and its rate limits."""

from contracts.security.actor import (
    SLACK_ACTOR_ISSUER_PREFIX,
    ActorKind,
    ActorReference,
    PersonLink,
    PersonLinkState,
    UnresolvedReason,
    slack_actor_reference,
)
from contracts.security.authenticator import Authenticator
from contracts.security.authorizer import Authorizer
from contracts.security.permissions import Permission, PermissionAction, PermissionLevel, is_permission_id
from contracts.security.rate_limit import RateDecision, RateLimiter, RatePolicy

__all__ = [
    "ActorKind",
    "ActorReference",
    "Authenticator",
    "Authorizer",
    "Permission",
    "PersonLink",
    "PersonLinkState",
    "PermissionAction",
    "PermissionLevel",
    "RateDecision",
    "RateLimiter",
    "RatePolicy",
    "SLACK_ACTOR_ISSUER_PREFIX",
    "UnresolvedReason",
    "is_permission_id",
    "slack_actor_reference",
]
