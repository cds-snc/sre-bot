"""The registered Authenticator's outer step: resolve each authenticated caller to a person (decisions/security.md).

It wraps the rate-limited JWT Authenticator, so a refused or limited token never reaches the people
records, and sets the reference's person link from the people capability's resolver, with the
requester's address for the audit of a link it makes. Resolution never refuses: an unexpected
failure leaves the caller unresolved, which a consumer granting by person denies.
"""

import dataclasses

import structlog

from capabilities.people.api import CallerResolver
from contracts.operations import OperationResult
from contracts.security import ActorReference, Authenticator, PersonLink, UnresolvedReason
from server.request_source import current_source_address

logger = structlog.get_logger(__name__)


class LinkingAuthenticator(Authenticator):
    """Delegates to another Authenticator, then resolves the accepted caller's person."""

    def __init__(self, authenticator: Authenticator, resolver: CallerResolver) -> None:
        self._authenticator = authenticator
        self._resolver = resolver

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        """The inner answer; when it accepts the token, the actor with its person link set."""
        result = await self._authenticator.authenticate(bearer_token)
        if not result.is_success or result.data is None:
            return result
        try:
            person = await self._resolver.resolve(result.data, source_address=current_source_address())
        except Exception:  # noqa: BLE001 - shadow resolution must never fail a request; the caller stays unresolved
            logger.exception("people_caller_link_crashed")
            person = PersonLink.unresolved(UnresolvedReason.ERROR)
        return OperationResult.success(dataclasses.replace(result.data, person=person))
