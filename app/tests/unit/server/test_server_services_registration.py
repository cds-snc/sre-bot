"""Unit tests for the host registration of core services in the svcs registry.

The AWS client factory used by server.services is replaced with a MagicMock, so
the real DynamoDB-backed stores are constructed without any client or network.
The tests assert resolution by Protocol key, the per-registry singleton
lifetime, that a fake registered later replaces the host factory, that the
authenticator builds with no connection opened (socket connects raise), and an AST
scan proving the concrete store classes are named only in server/services.py
outside the infrastructure that defines them.
"""

import ast
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import svcs

from capabilities.people.api import CallerResolver
from contracts.coordination import ConditionalWriteStore
from contracts.languages import LanguagePolicy
from contracts.queue import DeadLetterRedrive, Outbox, QueueService
from contracts.records import RecordStore
from contracts.security import Authenticator, RateLimiter
from contracts.workplace import ConfiguredSystems, TenantVerifier
from infrastructure.coordination import DynamoDBConditionalWriteStore
from infrastructure.queue.sqs import SqsDeadLetterRedrive, SqsQueueService
from infrastructure.records.service import DynamoDBRecordStore
from infrastructure.security.jwks import get_jwks_manager
from server.security.linking_authenticator import LinkingAuthenticator
from server.services import CORE_SERVICES, register_core_services

pytestmark = pytest.mark.unit

APP_ROOT = Path(__file__).resolve().parents[3]
CONCRETE_NAMES = {
    "DynamoDBRecordStore",
    "DynamoDBConditionalWriteStore",
    "ValkeyRateLimiter",
    "InMemoryRateLimiter",
    "SqsQueueService",
    "SqsDeadLetterRedrive",
}


@pytest.fixture(autouse=True)
def _stub_aws_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    get_aws_client = MagicMock(return_value=MagicMock(spec=["put_item", "get_item", "delete_item"]))
    monkeypatch.setattr("server.services.get_aws_client", get_aws_client)
    return get_aws_client


def _registry() -> svcs.Registry:
    registry = svcs.Registry()
    register_core_services(registry)
    return registry


def test_core_services_cover_every_registered_contract() -> None:
    assert {entry.contract for entry in CORE_SERVICES} == {
        Authenticator,
        CallerResolver,
        RecordStore,
        ConditionalWriteStore,
        ConfiguredSystems,
        TenantVerifier,
        LanguagePolicy,
        RateLimiter,
        QueueService,
        DeadLetterRedrive,
        Outbox,
    }


def test_the_language_policy_resolves_from_the_validated_slice() -> None:
    """The base file's languages, English then French, reach every caller of the contract."""
    with svcs.Container(_registry()) as container:
        policy = container.get(LanguagePolicy)

    assert policy.reply_languages(None) == ("en-US", "fr-FR")


def test_the_authenticator_resolves_to_the_linking_one_without_a_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Building the authenticator and its caller resolver opens no connection: key sets and records are read per request."""

    def _no_connection(*args: object, **kwargs: object) -> None:
        raise AssertionError("building the authenticator must not open a connection")

    monkeypatch.setattr("socket.socket.connect", _no_connection)
    monkeypatch.setattr("socket.create_connection", _no_connection)
    get_jwks_manager.cache_clear()
    try:
        with svcs.Container(_registry()) as container:
            assert isinstance(container.get(Authenticator), LinkingAuthenticator)
    finally:
        get_jwks_manager.cache_clear()


def test_registered_contracts_resolve_to_the_dynamodb_stores() -> None:
    with svcs.Container(_registry()) as container:
        assert isinstance(container.get(RecordStore), DynamoDBRecordStore)
        assert isinstance(container.get(ConditionalWriteStore), DynamoDBConditionalWriteStore)


def test_the_queue_contracts_resolve_to_the_sqs_adapters_and_the_outbox(_stub_aws_client: MagicMock) -> None:
    """The queue adapters are built without a call to SQS: the URLs resolve on first use."""
    with svcs.Container(_registry()) as container:
        assert isinstance(container.get(QueueService), SqsQueueService)
        assert isinstance(container.get(DeadLetterRedrive), SqsDeadLetterRedrive)
        assert isinstance(container.get(Outbox), Outbox)

    sqs_calls = [call for call in _stub_aws_client.call_args_list if call.args == ("sqs",)]
    assert sqs_calls
    assert all(call.kwargs.get("read_timeout_seconds", 0) > 10 for call in sqs_calls)


def test_a_registry_builds_each_service_once_across_containers(_stub_aws_client: MagicMock) -> None:
    registry = _registry()

    with svcs.Container(registry) as first, svcs.Container(registry) as second:
        assert first.get(RecordStore) is second.get(RecordStore)
        assert first.get(ConditionalWriteStore) is second.get(ConditionalWriteStore)

    assert _stub_aws_client.call_count == 2


def test_a_new_registry_builds_new_instances() -> None:
    with svcs.Container(_registry()) as first, svcs.Container(_registry()) as second:
        assert first.get(RecordStore) is not second.get(RecordStore)


def test_a_fake_registered_after_the_host_replaces_its_factory() -> None:
    registry = _registry()
    fake = MagicMock(spec=RecordStore)

    registry.register_value(RecordStore, fake)

    with svcs.Container(registry) as container:
        assert container.get(RecordStore) is fake


def test_concrete_store_classes_are_named_only_in_the_host_registration() -> None:
    """Outside infrastructure/ (which defines them) only server/services.py may name the classes."""
    offenders: list[str] = []
    for source in sorted(APP_ROOT.rglob("*.py")):
        relative = source.relative_to(APP_ROOT)
        if relative.parts[0] in {"infrastructure", "tests", ".venv"} or relative == Path("server/services.py"):
            continue
        tree = ast.parse(source.read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
        offenders.extend(f"{relative}: {name}" for name in sorted(names & CONCRETE_NAMES))

    assert offenders == []
