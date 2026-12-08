"""A route obtains its caller from the Authenticator and its permission from the Authorizer.

The reference dependencies below are the pattern every entry point writes:
HTTPBearer(auto_error=False) for the OpenAPI bearer scheme, the request's svcs
container, the registered Authenticator, then the registered Authorizer; a refusal
is raised as OperationFailed and the host problem handler renders it. The app runs
the real host registration (the AWS client factory is a MagicMock), so the
unauthenticated cases go through the registered JwtAuthenticator; the accepted
cases register a JwtAuthenticator over runtime-generated keys and a stub key set,
and a StaticAuthorizer, after startup. Assertions cover the RFC 6750 challenges
(bare Bearer without a token, error="invalid_token" for a refused one), the 403 for
a permission not granted, the problem bodies, the actor handed to the route, and
the bearer scheme in the OpenAPI document.
"""

from collections.abc import AsyncGenerator
from typing import Annotated
from unittest.mock import MagicMock

import pytest
import svcs
from fastapi import Depends, FastAPI
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.testclient import TestClient

from contracts.http import OperationFailed
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference, Authenticator, Authorizer
from server.problems import install_problem_handler
from server.security.authenticator import JwtAuthenticator
from server.services import register_core_services
from tests.fixtures.bearer_tokens import (
    TEST_EMAIL,
    TEST_ISSUER,
    TEST_SUBJECT,
    generate_ec_key,
    issuer_settings,
    mint,
    stubbed_jwks_manager,
)
from tests.fixtures.static_authorizer import StaticAuthorizer

pytestmark = pytest.mark.unit

_bearer = HTTPBearer(auto_error=False)
ADMIN_PERMISSION = "webhooks.admin"


async def current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    services: svcs.fastapi.DepContainer,
) -> ActorReference:
    """The reference route dependency: the caller's actor, or a 401 problem with the RFC 6750 challenge."""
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
    """The reference permission check: the caller, once the Authorizer grants the route's permission."""
    authorizer = await services.aget(Authorizer)
    decision = await authorizer.require(actor, ADMIN_PERMISSION)
    if not decision.is_success:
        raise OperationFailed(decision)
    return actor


@pytest.fixture(autouse=True)
def _stub_aws_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("server.services.get_aws_client", MagicMock())


def _app() -> FastAPI:
    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        register_core_services(registry)
        yield

    app = FastAPI(lifespan=lifespan)
    install_problem_handler(app)

    @app.get("/whoami")
    async def whoami(actor: Annotated[ActorReference, Depends(current_actor)]) -> dict[str, str | None]:
        return {
            "kind": actor.kind.value,
            "issuer": actor.issuer,
            "subject": actor.subject,
            "display_email": actor.display_email,
        }

    @app.get("/admin")
    async def admin(actor: Annotated[ActorReference, Depends(admin_actor)]) -> dict[str, str]:
        return {"subject": actor.subject}

    return app


def test_a_request_without_a_token_gets_the_bare_bearer_challenge() -> None:
    with TestClient(_app()) as client:
        response = client.get("/whoami")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json()["type"] == "urn:problem:credentials-missing"


@pytest.mark.parametrize("authorization", ["Bearer not-a-jwt", "Bearer a.b.c"])
def test_a_refused_token_gets_the_invalid_token_challenge(authorization: str) -> None:
    with TestClient(_app()) as client:
        response = client.get("/whoami", headers={"Authorization": authorization})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'
    assert response.json() == {"type": "urn:problem:token-refused", "title": "Unauthorized", "status": 401}


def test_a_valid_token_hands_the_actor_to_the_route() -> None:
    key = generate_ec_key()
    settings = issuer_settings()

    with TestClient(_app()) as client:
        svcs.fastapi.get_registry(client).register_value(
            Authenticator, JwtAuthenticator(stubbed_jwks_manager(settings, key.public_key()), settings, "local")
        )
        response = client.get("/whoami", headers={"Authorization": f"Bearer {mint(key)}"})

    assert response.status_code == 200
    assert response.json() == {
        "kind": "user",
        "issuer": TEST_ISSUER,
        "subject": TEST_SUBJECT,
        "display_email": TEST_EMAIL,
    }


TEST_ACTOR = ActorReference(ActorKind.USER, TEST_ISSUER, TEST_SUBJECT)


@pytest.mark.parametrize(
    ("grants", "status"),
    [((), 403), (((TEST_ACTOR, ADMIN_PERMISSION),), 200)],
    ids=["not-granted", "granted"],
)
def test_the_permission_check_answers_403_unless_the_authorizer_grants(
    grants: tuple[tuple[ActorReference, str], ...], status: int
) -> None:
    key = generate_ec_key()
    settings = issuer_settings()

    with TestClient(_app()) as client:
        registry = svcs.fastapi.get_registry(client)
        registry.register_value(
            Authenticator, JwtAuthenticator(stubbed_jwks_manager(settings, key.public_key()), settings, "local")
        )
        registry.register_value(Authorizer, StaticAuthorizer(grants))
        response = client.get("/admin", headers={"Authorization": f"Bearer {mint(key)}"})

    assert response.status_code == status
    if status == 403:
        assert response.json() == {"type": "urn:problem:permission-denied", "title": "Forbidden", "status": 403}
        assert "WWW-Authenticate" not in response.headers


def test_the_openapi_document_declares_the_bearer_scheme_on_the_route() -> None:
    document = _app().openapi()

    assert document["components"]["securitySchemes"]["HTTPBearer"] == {"type": "http", "scheme": "bearer"}
    assert document["paths"]["/whoami"]["get"]["security"] == [{"HTTPBearer": []}]
