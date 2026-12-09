"""Builders for the /api/v1/webhooks route tests.

The app mounts the plugin's routes through its register_routes hook and installs the host problem
handler. Its lifespan registers a JwtAuthenticator over a key generated at runtime and a stub key
set, and an Authorizer: by default the host's, over the permission the plugin declares and no role,
which is what every deployment runs until group membership is wired. ``get_webhook_admin`` is
overridden with the service of an ``admin_fakes.admin`` build, so a test asserts on the stored items
and the audit events as the service tests do.
"""

from collections.abc import AsyncGenerator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from capabilities.webhooks import plugin
from capabilities.webhooks.entrypoints.http_admin import ADMIN_PERMISSION, get_webhook_admin
from contracts.security import ActorKind, ActorReference, Authenticator, Authorizer
from server.problems import install_problem_handler
from server.security.authenticator import JwtAuthenticator
from server.security.authorizer import HostAuthorizer
from tests.fixtures.bearer_tokens import TEST_ISSUER, TEST_SUBJECT, generate_ec_key, issuer_settings, mint, stubbed_jwks_manager
from tests.fixtures.static_authorizer import StaticAuthorizer
from tests.unit.capabilities.webhooks.admin_fakes import Admin

PREFIX = "/api/v1/webhooks"
ADMIN_ACTOR = ActorReference(ActorKind.USER, TEST_ISSUER, TEST_SUBJECT)
CLIENT_HOST = "198.51.100.7"


@dataclass
class Routes:
    """A client of the mounted routes, the bearer header of a valid token, and the service's build."""

    client: TestClient
    auth: dict[str, str]
    made: Admin


def host_authorizer() -> HostAuthorizer:
    """The host Authorizer over the plugin's declared permissions and no role."""
    return HostAuthorizer({permission.id: permission for permission in plugin.register_permissions()}, {}, membership=None)


def granted() -> StaticAuthorizer:
    """An Authorizer granting webhooks.admin to the test token's actor."""
    return StaticAuthorizer([(ADMIN_ACTOR, ADMIN_PERMISSION)])


def admin_app(made: Admin, authorizer: Authorizer | None = None) -> tuple[FastAPI, str]:
    """The app with the plugin's routes over ``made``, and a valid token for the test actor."""
    key = generate_ec_key()
    settings = issuer_settings()

    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        registry.register_value(
            Authenticator, JwtAuthenticator(stubbed_jwks_manager(settings, key.public_key()), settings, "local")
        )
        registry.register_value(Authorizer, authorizer if authorizer is not None else host_authorizer())
        yield

    app = FastAPI(lifespan=lifespan)
    install_problem_handler(app)
    plugin.register_routes(app)
    app.dependency_overrides[get_webhook_admin] = lambda: made.service
    return app, mint(key)


@contextmanager
def routes(made: Admin, authorizer: Authorizer | None = None) -> Iterator[Routes]:
    """A started client of ``admin_app``; requests come from ``CLIENT_HOST``."""
    app, token = admin_app(made, granted() if authorizer is None else authorizer)
    with TestClient(app, client=(CLIENT_HOST, 50000)) as client:
        yield Routes(client=client, auth={"Authorization": f"Bearer {token}"}, made=made)
