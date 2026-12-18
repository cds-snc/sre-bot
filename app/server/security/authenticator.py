"""The host Authenticator: resolves a bearer token to an actor reference over today's JWT validation.

The dev bypass is checked first by the same function get_current_user uses. A
JWT is then validated by validate_jwt_token (trusted issuer, its key set, its
audience, its pinned asymmetric algorithms, a required expiry) in a worker
thread, since a key-set fetch on a key miss blocks. Then the token's own type
decides its kind (RFC 9068 2.2): when the issuer names a token_type, the typ
header must match it, and a user actor comes only from a Backstage user token
whose subject is a full user entity ref (user:<namespace>/<name>). Any other token has no known kind and is
refused until machine principals are mapped. Neither the token nor its claims
are logged; a refusal logs the issuer and the reason.
"""

import asyncio
import re
from collections.abc import Mapping

import jwt
import structlog
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference
from infrastructure.security.current_user import dev_bypass_accepts
from infrastructure.security.jwks import JWKSManager
from infrastructure.security.jwt import validate_jwt_token
from infrastructure.security.settings import SecuritySettings

logger = structlog.get_logger(__name__)

BACKSTAGE_USER_TYPE = "vnd.backstage.user"
# A full Backstage user entity ref, as the sign-in resolver issues it in sub: user:<namespace>/<name>.
# Namespace: [a-zA-Z0-9] runs separated by "-"; name: [a-zA-Z0-9] runs separated by "-", "_" or ".";
# each at most 63 characters (Backstage descriptor format). Separators split the runs, so no two
# repeats can match the same characters (security.md, request limits).
_BACKSTAGE_USER_REF = re.compile(r"user:([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)/([A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*)")
_ENTITY_PART_MAX = 63
DEV_BYPASS_ISSUER = "urn:sre-bot:dev-bypass"
DEV_BYPASS_SUBJECT = "dev@local"


def _refused() -> OperationResult[ActorReference]:
    return OperationResult.error(OperationStatus.UNAUTHORIZED, "Invalid token", ErrorCode.TOKEN_REFUSED)


def _is_backstage_user_ref(subject: str) -> bool:
    match = _BACKSTAGE_USER_REF.fullmatch(subject)
    return match is not None and all(len(part) <= _ENTITY_PART_MAX for part in match.groups())


class JwtAuthenticator:
    """Authenticator over the trusted issuers of the security settings slice."""

    def __init__(self, jwks_manager: JWKSManager, settings: SecuritySettings, environment: str) -> None:
        self._jwks_manager = jwks_manager
        self._settings = settings
        self._environment = environment
        self._token_types: Mapping[str, str | None] = {entry.issuer: entry.token_type for entry in settings.issuers}

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        """Return the actor the token authenticates, or UNAUTHORIZED with TOKEN_REFUSED."""
        if dev_bypass_accepts(bearer_token, self._settings, self._environment):
            return OperationResult.success(
                ActorReference(ActorKind.USER, DEV_BYPASS_ISSUER, DEV_BYPASS_SUBJECT, DEV_BYPASS_SUBJECT)
            )
        return await asyncio.to_thread(self._resolve, bearer_token)

    def _resolve(self, token: str) -> OperationResult[ActorReference]:
        try:
            payload = validate_jwt_token(self._jwks_manager, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        except HTTPException as error:
            if error.status_code != 401:
                raise
            return _refused()

        # The signature covers the header, so after validation its typ is the issuer's word.
        issuer = str(payload["iss"])
        token_type = jwt.get_unverified_header(token).get("typ")
        expected_type = self._token_types.get(issuer)
        if expected_type is not None and token_type != expected_type:
            logger.warning("token_refused", issuer=issuer, reason="token_type")
            return _refused()

        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject:
            logger.warning("token_refused", issuer=issuer, reason="no_subject")
            return _refused()
        if token_type != BACKSTAGE_USER_TYPE or not _is_backstage_user_ref(subject):
            logger.warning("token_refused", issuer=issuer, reason="unknown_actor_kind")
            return _refused()

        email = payload.get("email")
        display_email = email if isinstance(email, str) and email else None
        verified = payload.get("email_verified")
        email_verified = verified if isinstance(verified, bool) else None
        return OperationResult.success(ActorReference(ActorKind.USER, issuer, subject, display_email, email_verified))
