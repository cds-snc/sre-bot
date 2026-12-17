"""POST /api/v1/admin/queue/redrive: authenticated, authorized and audited replay of the dead-letter queue.

The app mounts the plugin's routes through its register_routes hook and installs the host problem
handler. Its lifespan registers a JwtAuthenticator over a key generated at runtime, an Authorizer
(the host's over the plugin's declared permission and no role, or a static grant), and the
in-memory dead-letter redrive over an in-memory queue, or a stub failing with an unregistered code. The audit trail is replaced through
dependency_overrides with the in-memory trail, so each test asserts on the answer, the queue and
the recorded events.
"""

from collections.abc import AsyncGenerator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditOutcome, AuditSurface
from capabilities.queue import plugin
from capabilities.queue.api import ADMIN_PERMISSION
from capabilities.queue.entrypoints.http_admin import get_audit_trail
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.queue import DeadLetterRedrive, QueueMessage, RedriveStarted, parse_message
from contracts.security import ActorKind, ActorReference, Authenticator, Authorizer
from infrastructure.queue.in_memory import InMemoryDeadLetterRedrive, InMemoryQueue
from server.problems import install_problem_handler
from server.security.authenticator import JwtAuthenticator
from server.security.authorizer import HostAuthorizer
from tests.fixtures.bearer_tokens import TEST_ISSUER, TEST_SUBJECT, generate_ec_key, issuer_settings, mint, stubbed_jwks_manager
from tests.fixtures.static_authorizer import StaticAuthorizer

pytestmark = pytest.mark.unit

ROUTE = "/api/v1/admin/queue/redrive"
ACTOR = ActorReference(ActorKind.USER, TEST_ISSUER, TEST_SUBJECT)
CLIENT_HOST = "198.51.100.7"


@dataclass
class _Routes:
    client: TestClient
    auth: dict[str, str]
    queue: InMemoryQueue
    redrive: InMemoryDeadLetterRedrive
    audit: InMemoryAuditTrail


def _host_authorizer() -> HostAuthorizer:
    return HostAuthorizer({permission.id: permission for permission in plugin.register_permissions()}, {}, membership=None)


class _RawAdapterError(DeadLetterRedrive):
    """Fails as the SQS adapter does on an error code the host does not register."""

    def start(self) -> OperationResult[RedriveStarted]:
        return OperationResult.error(OperationStatus.PERMANENT_ERROR, "move tasks are not supported", "UnsupportedOperation")


@contextmanager
def _routes(authorizer: Authorizer, failing: DeadLetterRedrive | None = None) -> Iterator[_Routes]:
    key = generate_ec_key()
    settings = issuer_settings()
    queue = InMemoryQueue(visibility_timeout_seconds=0, max_receive_count=1)
    redrive = InMemoryDeadLetterRedrive(queue)
    audit = InMemoryAuditTrail()

    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        registry.register_value(
            Authenticator, JwtAuthenticator(stubbed_jwks_manager(settings, key.public_key()), settings, "local")
        )
        registry.register_value(Authorizer, authorizer)
        registry.register_value(DeadLetterRedrive, failing or redrive)
        yield

    app = FastAPI(lifespan=lifespan)
    install_problem_handler(app)
    plugin.register_routes(app)
    app.dependency_overrides[get_audit_trail] = lambda: audit
    with TestClient(app, client=(CLIENT_HOST, 50000)) as client:
        yield _Routes(client, {"Authorization": f"Bearer {mint(key)}"}, queue, redrive, audit)


def _dead_letter(queue: InMemoryQueue) -> None:
    queue.send(
        QueueMessage(id="ping:1", source="tests.queue", type="tests.queue.ping.v1", subject="item:1", time=datetime.now(UTC))
    )
    queue.receive(max_messages=1, wait_seconds=0)
    queue.receive(max_messages=1, wait_seconds=0)
    assert len(queue.dead_letter_bodies()) == 1


def test_without_a_bearer_token_the_answer_is_401_and_nothing_moves():
    with _routes(StaticAuthorizer([(ACTOR, ADMIN_PERMISSION)])) as routes:
        _dead_letter(routes.queue)

        answer = routes.client.post(ROUTE)

    assert answer.status_code == 401
    assert answer.headers["content-type"] == "application/problem+json"
    assert len(routes.queue.dead_letter_bodies()) == 1
    assert routes.audit.events == []


def test_without_the_admin_permission_the_answer_is_403_and_nothing_moves():
    with _routes(_host_authorizer()) as routes:
        _dead_letter(routes.queue)

        answer = routes.client.post(ROUTE, headers=routes.auth)

    assert answer.status_code == 403
    assert len(routes.queue.dead_letter_bodies()) == 1
    assert routes.audit.events == []


def test_an_admin_starts_the_redrive_and_the_action_is_audited():
    with _routes(StaticAuthorizer([(ACTOR, ADMIN_PERMISSION)])) as routes:
        _dead_letter(routes.queue)

        answer = routes.client.post(ROUTE, headers=routes.auth)

    assert answer.status_code == 202
    assert answer.json() == {"task_handle": "redrive-1"}
    assert routes.queue.dead_letter_bodies() == []
    back = routes.queue.receive(max_messages=10, wait_seconds=0).data or ()
    assert [parse_message(message.body).id for message in back] == ["ping:1"]
    (event,) = routes.audit.events
    assert event.action == "queue.dead_letter.redrive"
    assert event.actor == ACTOR
    assert event.outcome is AuditOutcome.APPLIED
    assert event.surface is AuditSurface.API
    assert event.source_address == CLIENT_HOST
    assert (event.target.kind, event.target.id) == ("dead_letter_queue", "work")


def test_a_redrive_already_running_answers_409_and_is_audited_as_refused():
    with _routes(StaticAuthorizer([(ACTOR, ADMIN_PERMISSION)])) as routes:
        routes.redrive.running = True

        answer = routes.client.post(ROUTE, headers=routes.auth)

    assert answer.status_code == 409
    (event,) = routes.audit.events
    assert event.outcome is AuditOutcome.REFUSED
    assert event.error_code is ErrorCode.INVALID_STATE


def test_an_unregistered_adapter_error_answers_a_problem_and_is_audited_with_the_fallback_code():
    with _routes(StaticAuthorizer([(ACTOR, ADMIN_PERMISSION)]), _RawAdapterError()) as routes:
        answer = routes.client.post(ROUTE, headers=routes.auth)

    assert answer.status_code == 400
    assert answer.headers["content-type"] == "application/problem+json"
    assert "UnsupportedOperation" not in answer.text
    (event,) = routes.audit.events
    assert event.outcome is AuditOutcome.REFUSED
    assert event.error_code is ErrorCode.UNEXPECTED_ERROR


def test_the_permission_is_declared_by_the_plugin_as_a_role_write_permission():
    (permission,) = plugin.register_permissions()

    assert permission.id == ADMIN_PERMISSION == "queue.admin"
    assert permission.privileged is False
