"""Every /api/v1/webhooks route authenticates its caller and requires webhooks.admin.

Each route is called with no token, a refused token, a valid token under the host Authorizer with
no role configured (every deployment until group membership is wired), and a valid token that a
static Authorizer grants webhooks.admin. Assertions cover the RFC 6750 challenges, the 403 problem
of deny by default, and a success only once the permission is granted, so no route is left open.
"""

from typing import Any

import pytest

from capabilities.webhooks.domain.inbox import ItemState
from tests.unit.capabilities.webhooks.admin_fakes import admin, stored_instance, stored_item
from tests.unit.capabilities.webhooks.admin_route_fakes import PREFIX, host_authorizer, routes

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("route_configuration")]

DELIVERY_ID = "ZGVsaXZlcnktMQ"  # URL-safe base64 of the seeded delivery id "delivery-1"

# (method, path, JSON body, extra headers, success status)
ROUTES: list[tuple[str, str, dict[str, Any] | None, dict[str, str], int]] = [
    ("GET", PREFIX, None, {}, 200),
    ("GET", f"{PREFIX}/ref-1", None, {}, 200),
    ("GET", f"{PREFIX}/ref-1/observations", None, {}, 200),
    ("PATCH", f"{PREFIX}/ref-1", {"name": "renamed"}, {"If-Match": '"3"'}, 200),
    ("POST", f"{PREFIX}/ref-1/disable", None, {}, 200),
    ("POST", f"{PREFIX}/ref-1/enable", None, {}, 200),
    ("GET", f"{PREFIX}/ref-1/deliveries", None, {}, 200),
    ("POST", f"{PREFIX}/ref-1/deliveries/{DELIVERY_ID}/replay", None, {}, 200),
]
IDS = [f"{method} {path.removeprefix(PREFIX) or '/'}" for method, path, *_ in ROUTES]


def _made() -> Any:
    return admin(stored_instance("ref-1"), inbox=[stored_item("delivery-1", state=ItemState.DEAD)])


@pytest.mark.parametrize(("method", "path", "body", "headers", "status"), ROUTES, ids=IDS)
def test_a_route_without_a_token_answers_401_with_the_bare_challenge(
    method: str, path: str, body: dict[str, Any] | None, headers: dict[str, str], status: int
) -> None:
    with routes(_made()) as api:
        response = api.client.request(method, path, json=body, headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json()["type"] == "urn:problem:credentials-missing"


@pytest.mark.parametrize(("method", "path", "body", "headers", "status"), ROUTES, ids=IDS)
def test_a_route_with_a_refused_token_answers_401_invalid_token(
    method: str, path: str, body: dict[str, Any] | None, headers: dict[str, str], status: int
) -> None:
    with routes(_made()) as api:
        response = api.client.request(method, path, json=body, headers={**headers, "Authorization": "Bearer a.b.c"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'


@pytest.mark.parametrize(("method", "path", "body", "headers", "status"), ROUTES, ids=IDS)
def test_a_route_denies_by_default_with_403_and_writes_nothing(
    method: str, path: str, body: dict[str, Any] | None, headers: dict[str, str], status: int
) -> None:
    made = _made()
    with routes(made, host_authorizer()) as api:
        response = api.client.request(method, path, json=body, headers={**headers, **api.auth})

    assert response.status_code == 403
    assert response.json() == {"type": "urn:problem:permission-denied", "title": "Forbidden", "status": 403}
    assert made.stored()["revision"] == 3
    assert made.audit.events == []


@pytest.mark.parametrize(("method", "path", "body", "headers", "status"), ROUTES, ids=IDS)
def test_a_route_succeeds_once_webhooks_admin_is_granted(
    method: str, path: str, body: dict[str, Any] | None, headers: dict[str, str], status: int
) -> None:
    with routes(_made()) as api:
        response = api.client.request(method, path, json=body, headers={**headers, **api.auth})

    assert response.status_code == status, response.text
