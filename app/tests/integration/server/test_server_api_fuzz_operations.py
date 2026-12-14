"""Every operation the application can mount answers generated requests without a server error.

The real application is built by the factory on the ci configuration, then every plugin entry
point, enabled or not, registers its routes on it, so the OpenAPI document lists every
operation production could mount. Schemathesis reads that document in-process and calls each
operation through the ASGI app, its middleware and exception handlers included.

Stubs: a test lifespan serves a fresh fake service registry on each start (in-memory records,
the static authenticator, an authorizer granting the fake user the webhook and incident read
permissions, an empty content catalogue), and the dev bypass accepts FAKE_USER_TOKEN for routes that authenticate with
get_current_user. Every generated request carries that token.

Checks: no 5xx answer (not_a_server_error), no schema-invalid request accepted
(negative_data_rejection), and no authenticated operation answering a request without a valid
credential as it answers one with it (ignored_auth). The cases come from the Hypothesis
profile loaded by tests/conftest.py: derandomized in the pull-request suite, randomized in
the weekly run.

The access plugin is off everywhere and its handlers build real AWS and Google clients, so
its operations run in negative mode only: their authentication and input validation are
fuzzed, and no valid request reaches a handler. Schemathesis also counts a malformed Accept
header on a valid body as negative; nothing rejects it before the handler, so a hook drops
those cases for the access operations only. Every AWS endpoint points at a closed local port,
so a call that would leave the process fails at once, the same way locally and in CI.
"""

from collections.abc import AsyncIterator, Iterator

import pluggy
import pytest
import schemathesis
import svcs
from fastapi import FastAPI
from schemathesis import AuthContext, Case, HookContext
from schemathesis.checks import not_a_server_error
from schemathesis.config import SchemathesisConfig
from schemathesis.schemas import BaseSchema
from schemathesis.specs.openapi.checks import ignored_auth, negative_data_rejection

from capabilities.webhooks.entrypoints.http_admin import ADMIN_PERMISSION
from contracts.content import ContentCatalogue
from contracts.plugins.hookspecs import FeatureLifecycleSpecs
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from contracts.security import Authorizer
from features.incident.response.entrypoints.http import READ_PERMISSION, READ_RESTRICTED_PERMISSION
from infrastructure.content.in_memory import InMemoryContentCatalogue
from infrastructure.security.settings import get_security_settings
from server.server import create_app
from tests.fixtures.service_registry import build_fake_service_registry
from tests.fixtures.static_authenticator import FAKE_USER_ACTOR, FAKE_USER_TOKEN
from tests.fixtures.static_authorizer import StaticAuthorizer

pytestmark = [pytest.mark.integration, pytest.mark.generated]

ACCESS_PATHS = "^/api/v1/access/"

# Operations left out, each with its reason. Their inputs are a bare path string or nothing,
# so negative mode has no invalid case to send, and any request reaches a handler that loads
# the access runtime configuration and its real clients. TODO(TASK-166) fuzzes them over fakes
# when the access rebuild replaces those clients.
EXCLUDED_GET_PATHS = [
    "/api/v1/access/catalog",
    "/api/v1/access/catalog/{platform}",
    "/api/v1/access/requests/{request_id}",
]

# The webhook ingress looks its id up in DynamoDB through the legacy webhook store, which no fake
# replaces, so a generated request would leave the process. Its parsers and signature checks have
# their own adversarial tests. TODO(TASK-37.4) fuzzes it once the cutover serves it from the
# capability's store.
EXCLUDED_POST_PATHS = [
    "/hook/{webhook_id}",
    "/api/v1/hook/{webhook_id}",
]

GRANTED_PERMISSIONS = [ADMIN_PERMISSION, READ_PERMISSION, READ_RESTRICTED_PERMISSION]

# Port 9 (discard) is closed on the runner and the devcontainer; one attempt, so a stray call fails fast.
UNREACHABLE_AWS_ENDPOINT = "http://127.0.0.1:9"


def _fake_services() -> svcs.Registry:
    registry = build_fake_service_registry()
    registry.register_value(Authorizer, StaticAuthorizer([(FAKE_USER_ACTOR, permission) for permission in GRANTED_PERMISSIONS]))
    registry.register_value(ContentCatalogue, InMemoryContentCatalogue())
    return registry


def _build_app() -> FastAPI:
    app = create_app()
    plugins = pluggy.PluginManager(PLUGIN_NAMESPACE)
    plugins.add_hookspecs(FeatureLifecycleSpecs)
    plugins.load_setuptools_entrypoints(PLUGIN_NAMESPACE)
    for plugin in plugins.get_plugins():
        register = getattr(plugin, "register_routes", None)
        if register is not None:
            register(app=app)

    async def serve(app: FastAPI, registry: svcs.Registry) -> AsyncIterator[None]:
        del app, registry
        yield

    # svcs closes the registry when a lifespan ends, and each operation starts its own.
    app.router.lifespan_context = lambda application: svcs.fastapi.lifespan(serve, registry=_fake_services())(application)
    return app


def _has_no_accept_header(context: HookContext, case: Case) -> bool:
    """False for a case that sends its own Accept header, which nothing rejects before the handler runs."""
    del context
    return "Accept" not in (case.headers or {})


@pytest.fixture
def api_schema(monkeypatch: pytest.MonkeyPatch, static_aws_credentials: None) -> Iterator[BaseSchema]:
    """The OpenAPI schema of the application with every plugin's routes, loaded in-process."""
    del static_aws_credentials
    monkeypatch.delenv("AWS_ENDPOINT_URL_DYNAMODB", raising=False)
    monkeypatch.setenv("AWS_ENDPOINT_URL", UNREACHABLE_AWS_ENDPOINT)
    monkeypatch.setenv("AWS_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("SECURITY__DEV_BYPASS_ENABLED", "true")
    monkeypatch.setenv("SECURITY__DEV_BYPASS_TOKEN", FAKE_USER_TOKEN)
    get_security_settings.cache_clear()
    config = SchemathesisConfig.from_dict(
        {"operations": [{"include-path-regex": ACCESS_PATHS, "generation": {"mode": "negative"}}]}
    )
    loaded = schemathesis.openapi.from_asgi("/openapi.json", _build_app(), config=config)
    # TODO(TASK-166) goes with the negative mode above, once fakes stand behind the access handlers.
    loaded.hook("filter_case").apply_to(path_regex=ACCESS_PATHS)(_has_no_accept_header)
    yield loaded
    get_security_settings.cache_clear()


schema = (
    schemathesis.pytest.from_fixture("api_schema")
    .exclude(method="GET", path=EXCLUDED_GET_PATHS)
    .exclude(method="POST", path=EXCLUDED_POST_PATHS)
)


@schema.auth()
class FakeUserBearer:
    """Sends the fake user's bearer token on every generated request."""

    def get(self, case: Case, context: AuthContext) -> str:
        del case, context
        return FAKE_USER_TOKEN

    def set(self, case: Case, data: str, context: AuthContext) -> None:
        del context
        case.headers = {**(case.headers or {}), "Authorization": f"Bearer {data}"}


@schema.parametrize()
def test_every_operation_answers_generated_requests_without_a_server_error(case: Case) -> None:
    """No generated request gets a 5xx, an accepted invalid input, or an unauthenticated success."""
    case.call_and_validate(checks=[not_a_server_error, negative_data_rejection, ignored_auth])
