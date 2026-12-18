"""The registered Authenticator resolves each authenticated caller to a person, after the token checks.

A stub inner Authenticator answers a fixed result and a stub resolver records what it was asked,
so the tests observe the wrapper alone: a refused token never reaches the resolver, an accepted
one carries the resolver's person link and the requester's address from the request context, and
a resolver that fails unexpectedly leaves the caller unresolved instead of refusing the request.
"""

import pytest
from structlog.testing import capture_logs

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference, Authenticator, PersonLink, UnresolvedReason
from server.request_source import reset_source_address, set_source_address
from server.security.linking_authenticator import LinkingAuthenticator

pytestmark = pytest.mark.unit

ACTOR = ActorReference(ActorKind.USER, "https://backstage.test.invalid/api/auth", "user:default/test.person")
PERSON = "00000000-0000-4000-8000-000000000001"


class StubAuthenticator:
    def __init__(self, result: OperationResult[ActorReference]) -> None:
        self.result = result

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        return self.result


class StubResolver:
    def __init__(self, answer: PersonLink | Exception) -> None:
        self.answer = answer
        self.calls: list[tuple[ActorReference, str | None]] = []

    async def resolve(self, actor: ActorReference, *, source_address: str | None = None) -> PersonLink:
        self.calls.append((actor, source_address))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_the_wrapper_satisfies_the_contract() -> None:
    wrapper: Authenticator = LinkingAuthenticator(
        StubAuthenticator(OperationResult.success(ACTOR)), StubResolver(PersonLink.unlinked())
    )

    assert isinstance(wrapper, LinkingAuthenticator)


async def test_an_accepted_caller_carries_the_resolved_person_and_its_address_reaches_the_resolver() -> None:
    resolver = StubResolver(PersonLink.linked(PERSON))
    wrapper = LinkingAuthenticator(StubAuthenticator(OperationResult.success(ACTOR)), resolver)
    token = set_source_address("203.0.113.7")
    try:
        result = await wrapper.authenticate("token")
    finally:
        reset_source_address(token)

    assert result.data is not None and result.data.person == PersonLink.linked(PERSON)
    assert result.data == ACTOR
    assert resolver.calls == [(ACTOR, "203.0.113.7")]


async def test_a_refused_token_never_reaches_the_resolver() -> None:
    refused: OperationResult[ActorReference] = OperationResult.error(
        OperationStatus.UNAUTHORIZED, "Invalid token", ErrorCode.TOKEN_REFUSED
    )
    resolver = StubResolver(PersonLink.unlinked())

    result = await LinkingAuthenticator(StubAuthenticator(refused), resolver).authenticate("token")

    assert result is refused and resolver.calls == []


async def test_a_resolver_that_raises_leaves_the_caller_unresolved_and_the_request_served() -> None:
    wrapper = LinkingAuthenticator(StubAuthenticator(OperationResult.success(ACTOR)), StubResolver(RuntimeError("bug")))

    with capture_logs() as logs:
        result = await wrapper.authenticate("token")

    assert result.is_success and result.data is not None
    assert result.data.person == PersonLink.unresolved(UnresolvedReason.ERROR)
    assert [log["event"] for log in logs] == ["people_caller_link_crashed"]
