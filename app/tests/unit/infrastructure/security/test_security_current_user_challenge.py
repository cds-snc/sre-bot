"""get_current_user answers a refused token with the RFC 6750 invalid_token challenge and an unchanged body.

A route depends on get_current_user; the JWKS manager dependency is overridden
with one whose key-set client is a stub over runtime-generated keys, and the
security settings and host info read by current_user are patched with explicit
values, so the real JWT validation runs with no network call and no bypass.
RFC 9110 15.5.2 requires WWW-Authenticate on every 401: a missing token gets the
bare Bearer challenge, a refused one error="invalid_token", and the body keeps
its existing detail so no caller parsing it breaks.
"""

from collections.abc import Iterator
from typing import Annotated
from unittest.mock import patch

import pytest
from fastapi import FastAPI, Security
from fastapi.testclient import TestClient

from contracts.configuration import HostInfo
from infrastructure.security import get_current_user
from infrastructure.security.jwks import get_jwks_manager
from infrastructure.security.models import User
from tests.fixtures.bearer_tokens import generate_ec_key, issuer_settings, mint, stubbed_jwks_manager

pytestmark = pytest.mark.unit

_KEY = generate_ec_key()


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = issuer_settings()
    app = FastAPI()

    @app.get("/me")
    def me(user: Annotated[User, Security(get_current_user)]) -> dict[str, str]:
        return {"user_id": user.user_id}

    app.dependency_overrides[get_jwks_manager] = lambda: stubbed_jwks_manager(settings, _KEY.public_key())
    host = HostInfo(environment="local", git_sha="test-sha", public_base_url="http://127.0.0.1:8000")
    with (
        patch("infrastructure.security.current_user.get_security_settings", return_value=settings),
        patch("infrastructure.security.current_user.host_info", return_value=host),
        TestClient(app) as test_client,
    ):
        yield test_client


def test_a_valid_token_is_accepted_without_a_challenge(client: TestClient) -> None:
    response = client.get("/me", headers={"Authorization": f"Bearer {mint(_KEY)}"})

    assert response.status_code == 200
    assert "WWW-Authenticate" not in response.headers


def test_a_missing_token_keeps_the_bare_bearer_challenge(client: TestClient) -> None:
    response = client.get("/me")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": "Not authenticated"}


@pytest.mark.parametrize(
    ("token", "detail"),
    [
        (mint(_KEY, claims={"aud": "another-audience"}), "Invalid token"),
        (mint(generate_ec_key()), "Invalid token"),
        (mint(_KEY, claims={"iss": "https://untrusted.test.invalid"}), "Untrusted or missing token issuer"),
        ("not-a-jwt", "Issuer not found in token"),
        (mint(_KEY, claims={"iss": ["https://idp.test.invalid/api/auth"]}), "Issuer not found in token"),
    ],
    ids=["wrong-audience", "foreign-key", "untrusted-issuer", "garbage", "issuer-not-a-string"],
)
def test_a_refused_token_gets_the_invalid_token_challenge_and_the_same_body(client: TestClient, token: str, detail: str) -> None:
    response = client.get("/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'
    assert response.json() == {"detail": detail}
