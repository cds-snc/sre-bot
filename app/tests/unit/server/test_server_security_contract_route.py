"""A route obtains its caller from the Authenticator contract through its own dependency.

The reference dependency below is the pattern every entry point writes:
HTTPBearer(auto_error=False) for the OpenAPI bearer scheme, the request's svcs
container, then the registered Authenticator. The app runs the real host
registration (the AWS client factory is a MagicMock), so the unauthenticated
cases go through the registered JwtAuthenticator; the accepted case registers a
JwtAuthenticator over runtime-generated keys and a stub key set after startup.
Assertions cover the RFC 6750 challenges (bare Bearer without a token,
error="invalid_token" for a refused one), today's body, the actor handed to the
route, and the bearer scheme in the OpenAPI document.
"""

from collections.abc import AsyncGenerator
from typing import Annotated
from unittest.mock import MagicMock

import pytest
import svcs
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.testclient import TestClient

from contracts.security import ActorReference, Authenticator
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

pytestmark = pytest.mark.unit

_bearer = HTTPBearer(auto_error=False)


async def current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    services: svcs.fastapi.DepContainer,
) -> ActorReference:
    """The reference route dependency: the caller's actor, or 401 with the RFC 6750 challenge."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    authenticator = await services.aget(Authenticator)
    result = await authenticator.authenticate(credentials.credentials)
    if not result.is_success or result.data is None:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
        )
    return result.data


@pytest.fixture(autouse=True)
def _stub_aws_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("server.services.get_aws_client", MagicMock())


def _app() -> FastAPI:
    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        register_core_services(registry)
        yield

    app = FastAPI(lifespan=lifespan)

    @app.get("/whoami")
    async def whoami(actor: Annotated[ActorReference, Depends(current_actor)]) -> dict[str, str | None]:
        return {
            "kind": actor.kind.value,
            "issuer": actor.issuer,
            "subject": actor.subject,
            "display_email": actor.display_email,
        }

    return app


def test_a_request_without_a_token_gets_the_bare_bearer_challenge() -> None:
    with TestClient(_app()) as client:
        response = client.get("/whoami")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": "Not authenticated"}


@pytest.mark.parametrize("authorization", ["Bearer not-a-jwt", "Bearer a.b.c"])
def test_a_refused_token_gets_the_invalid_token_challenge(authorization: str) -> None:
    with TestClient(_app()) as client:
        response = client.get("/whoami", headers={"Authorization": authorization})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'
    assert response.json() == {"detail": "Not authenticated"}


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


def test_the_openapi_document_declares_the_bearer_scheme_on_the_route() -> None:
    document = _app().openapi()

    assert document["components"]["securitySchemes"]["HTTPBearer"] == {"type": "http", "scheme": "bearer"}
    assert document["paths"]["/whoami"]["get"]["security"] == [{"HTTPBearer": []}]
