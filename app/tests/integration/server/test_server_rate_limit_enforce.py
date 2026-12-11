"""The application limits anonymous callers per address and authenticated callers per principal.

The real create_app runs with probe routes added: a public one, one on the
Authenticator contract's route pattern, and one on get_current_user. Its lifespan is
replaced by one serving a registry that holds an in-memory limiter and the host's
rate-limited authenticator over a static one, so no store, key set or network is used.
The limits are set to small amounts through the environment. Assertions cover which
requests share a count, the 429 problem answer, and that no request header lifts a limit.
"""

from collections.abc import AsyncIterator, Iterator
from typing import Annotated, Any

import pytest
import svcs
from fastapi import Depends, FastAPI, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.testclient import TestClient

from contracts.http import PROBLEM_MEDIA_TYPE, OperationFailed
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference, Authenticator, RateLimiter
from infrastructure.rate_limit.in_memory import InMemoryRateLimiter
from infrastructure.security import get_current_user
from server import server
from server.security.rate_limited_authenticator import RateLimitedAuthenticator
from server.security.settings import get_rate_limit_settings

pytestmark = pytest.mark.integration

ISSUER = "https://issuer.example"
ACTORS = {
    "alice": ActorReference(ActorKind.USER, ISSUER, "alice"),
    "bob": ActorReference(ActorKind.USER, ISSUER, "bob"),
    "alice-machine": ActorReference(ActorKind.MACHINE, ISSUER, "alice"),
    "alice-elsewhere": ActorReference(ActorKind.USER, "https://other.example", "alice"),
}
ANONYMOUS_LIMIT = 3
AUTHENTICATED_LIMIT = 5

_bearer = HTTPBearer(auto_error=False)


class _StaticActors:
    """Resolves each known token to its actor and refuses any other."""

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        actor = ACTORS.get(bearer_token)
        if actor is None:
            return OperationResult.error(OperationStatus.UNAUTHORIZED, "Invalid token", ErrorCode.TOKEN_REFUSED)
        return OperationResult.success(actor)


async def _actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)], services: svcs.fastapi.DepContainer
) -> ActorReference:
    if credentials is None:
        raise OperationFailed(OperationResult.error(OperationStatus.UNAUTHORIZED, "No token", ErrorCode.CREDENTIALS_MISSING))
    result = await (await services.aget(Authenticator)).authenticate(credentials.credentials)
    if result.data is None:
        raise OperationFailed(result)
    return result.data


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("RATE_LIMIT__ANONYMOUS", f"{ANONYMOUS_LIMIT}/minute")
    monkeypatch.setenv("RATE_LIMIT__PRINCIPAL", f"{AUTHENTICATED_LIMIT}/minute")
    get_rate_limit_settings.cache_clear()
    application = server.create_app()

    @application.get("/probe/public")
    async def public() -> dict[str, bool]:
        return {"ok": True}

    @application.get("/probe/whoami")
    async def whoami(actor: Annotated[ActorReference, Depends(_actor)]) -> dict[str, str]:
        return {"subject": actor.subject}

    @application.get("/probe/legacy-user")
    def legacy_user(user: Annotated[Any, Security(get_current_user)]) -> dict[str, bool]:
        return {"ok": bool(user)}

    limiter = InMemoryRateLimiter()
    registry = svcs.Registry()
    registry.register_value(RateLimiter, limiter)
    registry.register_value(Authenticator, RateLimitedAuthenticator(_StaticActors(), limiter, get_rate_limit_settings()))

    async def serve(app: FastAPI, registry: svcs.Registry) -> AsyncIterator[None]:
        del app, registry
        yield

    application.router.lifespan_context = lambda served: svcs.fastapi.lifespan(serve, registry=registry)(served)
    yield application
    get_rate_limit_settings.cache_clear()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, client=("192.0.2.1", 50000)) as started:
        yield started


def _statuses(client: TestClient, path: str, count: int, token: str | None = None) -> list[int]:
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    return [client.get(path, headers=headers).status_code for _ in range(count)]


def test_an_anonymous_caller_is_limited_per_address(app: FastAPI, client: TestClient) -> None:
    other = TestClient(app, client=("192.0.2.2", 50000))

    assert _statuses(client, "/probe/public", ANONYMOUS_LIMIT + 1) == [200] * ANONYMOUS_LIMIT + [429]
    assert other.get("/probe/public").status_code == 200


def test_a_refusal_is_problem_details_with_retry_after_and_the_request_id(client: TestClient) -> None:
    _statuses(client, "/probe/public", ANONYMOUS_LIMIT)

    refused = client.get("/probe/public", headers={"X-Request-ID": "req-7"})

    assert refused.status_code == 429
    assert refused.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert 1 <= int(refused.headers["retry-after"]) <= 60
    assert refused.json() == {
        "type": "urn:problem:caller-rate-limited",
        "title": "Too Many Requests",
        "status": 429,
        "request_id": "req-7",
    }


def test_no_request_header_lifts_the_anonymous_limit_on_a_public_route(client: TestClient) -> None:
    headers = {"Authorization": "Bearer alice", "X-Forwarded-For": "198.51.100.10"}

    statuses = [client.get("/probe/public", headers=headers).status_code for _ in range(ANONYMOUS_LIMIT + 1)]

    assert statuses == [200] * ANONYMOUS_LIMIT + [429]


def test_an_authenticated_caller_is_limited_per_principal(client: TestClient) -> None:
    assert _statuses(client, "/probe/whoami", AUTHENTICATED_LIMIT + 1, "alice") == [200] * AUTHENTICATED_LIMIT + [429]


@pytest.mark.parametrize("token", ["bob", "alice-machine", "alice-elsewhere"])
def test_another_principal_from_the_same_address_is_admitted(client: TestClient, token: str) -> None:
    """Subject, kind and issuer each make another principal."""
    _statuses(client, "/probe/whoami", AUTHENTICATED_LIMIT + 1, "alice")

    assert _statuses(client, "/probe/whoami", 1, token) == [200]


def test_a_principal_keeps_one_count_across_addresses(app: FastAPI, client: TestClient) -> None:
    _statuses(client, "/probe/whoami", AUTHENTICATED_LIMIT, "alice")

    with TestClient(app, client=("192.0.2.2", 50000)) as other:
        assert _statuses(other, "/probe/whoami", 1, "alice") == [429]


def test_failed_authentications_count_per_address(client: TestClient) -> None:
    """Each refused token counts on the address, whatever the token, and a valid caller behind it is still admitted."""
    headers = [{"Authorization": f"Bearer guess-{number}"} for number in range(ANONYMOUS_LIMIT + 1)]

    statuses = [client.get("/probe/whoami", headers=header).status_code for header in headers]

    assert statuses == [401] * ANONYMOUS_LIMIT + [429]
    assert _statuses(client, "/probe/whoami", 1, "alice") == [200]


@pytest.mark.parametrize("authorization", [None, "", "Basic YTpi", "Bearer", "Bearer "])
def test_a_protected_route_without_a_usable_token_counts_per_address(client: TestClient, authorization: str | None) -> None:
    """A request the Authenticator is never asked about is counted too, however its header is malformed."""
    headers = {} if authorization is None else {"Authorization": authorization}

    statuses = [client.get("/probe/whoami", headers=headers).status_code for _ in range(ANONYMOUS_LIMIT + 1)]

    assert statuses[-1] == 429


def test_a_route_on_get_current_user_counts_per_address(client: TestClient) -> None:
    """That dependency does not go through the Authenticator, so a token on it would otherwise escape every count."""
    assert _statuses(client, "/probe/legacy-user", ANONYMOUS_LIMIT + 1, "not-a-jwt")[-1] == 429


def test_the_openapi_document_declares_the_429_problem(app: FastAPI) -> None:
    answers = app.openapi()["paths"]["/probe/public"]["get"]["responses"]

    assert PROBLEM_MEDIA_TYPE in answers["429"]["content"]


def test_an_application_without_a_service_registry_still_limits(app: FastAPI) -> None:
    """Before startup there is no shared limiter; the replica's own counts apply rather than none."""
    unstarted = TestClient(app)

    assert _statuses(unstarted, "/probe/public", ANONYMOUS_LIMIT + 1)[-1] == 429
