"""The /api/v1/incidents read routes: authentication, permissions, answers and the OpenAPI document.

The app mounts the incident.response plugin's routes through its register_routes hook and installs
the host problem handler. Its lifespan registers a static authenticator and an authorizer: the host's
over the permissions the plugin declares and no role (what a deployment runs until one is configured),
or a static one granting the named permissions. The store dependency is replaced by an in-memory
store. Assertions cover the success bodies, every documented refusal, and that a hidden incident's
answer cannot be told from a missing one's.
"""

from collections.abc import AsyncGenerator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from contracts.operations import ErrorCode, OperationResult
from contracts.security import Authenticator, Authorizer
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentStatus, Severity
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.api import Incident, ReportReference
from features.incident.response import plugin
from features.incident.response.entrypoints.http import READ_PERMISSION, READ_RESTRICTED_PERMISSION, get_incident_store
from server.problems import install_problem_handler
from server.security.authorizer import HostAuthorizer
from tests.factories.incident import declared_incident, incident_on, incident_store_with
from tests.fixtures.static_authenticator import FAKE_USER_ACTOR, FAKE_USER_TOKEN, StaticAuthenticator
from tests.fixtures.static_authorizer import StaticAuthorizer

pytestmark = pytest.mark.unit

PREFIX = "/api/v1/incidents"
AUTH = {"Authorization": f"Bearer {FAKE_USER_TOKEN}"}
PATHS = [PREFIX, f"{PREFIX}/i-1"]


def _host_authorizer() -> HostAuthorizer:
    return HostAuthorizer({permission.id: permission for permission in plugin.register_permissions()}, {}, membership=None)


def _granting(*permissions: str) -> StaticAuthorizer:
    return StaticAuthorizer([(FAKE_USER_ACTOR, permission) for permission in permissions])


def _app(store: InMemoryIncidentStore, authorizer: Authorizer) -> FastAPI:
    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        registry.register_value(Authenticator, StaticAuthenticator())
        registry.register_value(Authorizer, authorizer)
        yield

    app = FastAPI(lifespan=lifespan)
    install_problem_handler(app)
    plugin.register_routes(app)
    app.dependency_overrides[get_incident_store] = lambda: store
    return app


@contextmanager
def _client(store: InMemoryIncidentStore, *permissions: str, authorizer: Authorizer | None = None) -> Iterator[TestClient]:
    with TestClient(_app(store, authorizer or _granting(*permissions))) as client:
        yield client


def _full_incident() -> Incident:
    return replace(
        incident_on("C0INCIDENT", "i-1"),
        status=IncidentStatus.READY_TO_BE_REVIEWED,
        severity=Severity.SEV2,
        product="Notify",
        detected_at=datetime(2026, 10, 1, 11, 0, tzinfo=UTC),
        report=ReportReference(
            system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="doc-1", url="https://docs.example.invalid/doc-1"
        ),
    )


@pytest.mark.parametrize("path", PATHS)
def test_a_request_without_a_token_answers_401_with_the_bare_challenge(path: str) -> None:
    with _client(incident_store_with(declared_incident("i-1")), READ_PERMISSION) as client:
        response = client.get(path)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["type"] == "urn:problem:credentials-missing"


@pytest.mark.parametrize("path", PATHS)
def test_a_refused_token_answers_401_invalid_token(path: str) -> None:
    with _client(incident_store_with(declared_incident("i-1")), READ_PERMISSION) as client:
        response = client.get(path, headers={"Authorization": "Bearer other"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'


@pytest.mark.parametrize("path", PATHS)
def test_every_caller_is_refused_with_403_while_no_role_grants_the_permission(path: str) -> None:
    with _client(incident_store_with(declared_incident("i-1")), authorizer=_host_authorizer()) as client:
        response = client.get(path, headers=AUTH)

    assert response.status_code == 403
    assert response.json() == {"type": "urn:problem:permission-denied", "title": "Forbidden", "status": 403}


@pytest.mark.parametrize("path", PATHS)
def test_the_restricted_permission_alone_does_not_open_the_api(path: str) -> None:
    with _client(incident_store_with(declared_incident("i-1")), READ_RESTRICTED_PERMISSION) as client:
        assert client.get(path, headers=AUTH).status_code == 403


def test_an_incident_is_read_with_stable_codes_and_typed_references() -> None:
    with _client(incident_store_with(_full_incident()), READ_PERMISSION) as client:
        response = client.get(f"{PREFIX}/i-1", headers=AUTH)

    assert response.status_code == 200
    assert response.json() == {
        "id": "i-1",
        "title": "Incident i-1",
        "status": "ready_to_be_reviewed",
        "severity": "sev2",
        "security_incident": False,
        "product": "Notify",
        "declared_at": "2026-10-01T12:00:00Z",
        "detected_at": "2026-10-01T11:00:00Z",
        "impact_started_at": None,
        "impact_ended_at": None,
        "conversation": {"system": "slack", "tenant": "T0SLACK", "id": "C0INCIDENT", "url": None},
        "report": {"system": "google", "tenant": "C0GOOGLE", "id": "doc-1", "url": "https://docs.example.invalid/doc-1"},
        "video_call": None,
        "postmortem_meeting": None,
        "external_case": None,
    }


@pytest.mark.parametrize(("unknown", "code"), [(False, None), (True, "unknown")])
def test_a_severity_that_cannot_be_read_is_told_from_one_that_was_not_rated(unknown: bool, code: str | None) -> None:
    incident = replace(declared_incident("i-1"), severity_unknown=unknown)
    with _client(incident_store_with(incident), READ_PERMISSION) as client:
        read = client.get(f"{PREFIX}/i-1", headers=AUTH).json()
        [listed] = client.get(PREFIX, headers=AUTH).json()["incidents"]

    assert read["severity"] == listed["severity"] == code


def test_the_list_is_paged_with_the_token_it_returns() -> None:
    store = incident_store_with(declared_incident("a"), declared_incident("b"))
    with _client(store, READ_PERMISSION) as client:
        first = client.get(PREFIX, params={"page_size": 1}, headers=AUTH).json()
        second = client.get(PREFIX, params={"page_size": 1, "page_token": first["next_page_token"]}, headers=AUTH).json()

    assert [incident["id"] for incident in first["incidents"]] == ["a"]
    assert [incident["id"] for incident in second["incidents"]] == ["b"]
    assert second["next_page_token"] is None


def test_a_security_incident_cannot_be_told_from_a_missing_one_without_the_restricted_permission() -> None:
    with _client(incident_store_with(declared_incident("i-1", security_incident=True)), READ_PERMISSION) as client:
        hidden = client.get(f"{PREFIX}/i-1", headers=AUTH)
        missing = client.get(f"{PREFIX}/i-2", headers=AUTH)
        listed = client.get(PREFIX, headers=AUTH)

    assert hidden.status_code == missing.status_code == 404
    assert hidden.content == missing.content
    assert {k: v for k, v in hidden.headers.items() if k != "date"} == {k: v for k, v in missing.headers.items() if k != "date"}
    assert listed.json() == {"incidents": [], "next_page_token": None}


def test_a_security_incident_is_read_and_listed_with_the_restricted_permission() -> None:
    store = incident_store_with(declared_incident("i-1", security_incident=True))
    with _client(store, READ_PERMISSION, READ_RESTRICTED_PERMISSION) as client:
        single = client.get(f"{PREFIX}/i-1", headers=AUTH)
        listed = client.get(PREFIX, headers=AUTH)

    assert single.json()["security_incident"] is True
    assert [incident["id"] for incident in listed.json()["incidents"]] == ["i-1"]


def test_a_restricted_check_that_cannot_be_made_hides_the_incident_and_keeps_the_list() -> None:
    class MembershipDown(StaticAuthorizer):
        async def require(self, actor: Any, permission_id: str) -> OperationResult[None]:
            if permission_id == READ_RESTRICTED_PERMISSION:
                return OperationResult.transient_error("directory down", "UNAVAILABLE")
            return OperationResult.success(None)

    store = incident_store_with(declared_incident("open"), declared_incident("secret", security_incident=True))
    with _client(store, authorizer=MembershipDown()) as client:
        single = client.get(f"{PREFIX}/secret", headers=AUTH)
        listed = client.get(PREFIX, headers=AUTH)

    assert single.status_code == 404
    assert [incident["id"] for incident in listed.json()["incidents"]] == ["open"]


@pytest.mark.parametrize("params", [{"page_size": 0}, {"page_size": 100000}, {"page_token": "other"}])
def test_a_bad_page_request_answers_400_with_its_reason(params: dict[str, Any]) -> None:
    with _client(incident_store_with(), READ_PERMISSION) as client:
        response = client.get(PREFIX, params=params, headers=AUTH)

    assert response.status_code == 400
    assert response.json()["type"] == "urn:problem:invalid-request"
    assert response.json()["detail"].startswith(next(iter(params)))


def test_an_unreadable_record_answers_a_generic_500_to_a_caller_who_may_see_it() -> None:
    class UnreadableStore(InMemoryIncidentStore):
        async def get(self, incident_id: str) -> OperationResult[Incident]:
            return OperationResult.permanent_error("operator text", ErrorCode.INCIDENT_RECORD_UNREADABLE)

    with _client(UnreadableStore(), READ_PERMISSION, READ_RESTRICTED_PERMISSION) as client:
        response = client.get(f"{PREFIX}/i-1", headers=AUTH)

    assert response.status_code == 500
    assert response.json()["type"] == "urn:problem:internal-server-error"
    assert "operator text" not in response.text


def test_the_openapi_document_describes_both_operations_and_every_field() -> None:
    document = _app(incident_store_with(), _granting()).openapi()

    operations = {path: item["get"] for path, item in document["paths"].items()}
    assert {path: set(operation["responses"]) for path, operation in operations.items()} == {
        PREFIX: {"200", "400", "401", "403", "422", "502", "503", "500"},
        f"{PREFIX}/{{incident_id}}": {"200", "401", "403", "404", "422", "500", "502", "503"},
    }
    for operation in operations.values():
        assert operation["tags"] == ["incidents"]
        assert operation["summary"].strip() and operation["description"].strip()
        assert operation["security"] == [{"HTTPBearer": []}]
    for name in ("IncidentResponse", "IncidentListResponse", "ResourceResponse"):
        for field, schema in document["components"]["schemas"][name]["properties"].items():
            assert schema.get("description", "").strip(), f"{name}.{field}"
