"""Unit tests for the service_registry test fixture.

The fixture builds a fresh svcs registry with the in-memory fakes under the core
contract keys, so a test resolves services without AWS clients and without
clearing any provider cache. Two tests write to the record store to show that
each test gets its own fakes. The configured-systems fake is Slack only unless a
test passes its own tenants to build_fake_service_registry. The authenticator is
the static fake: one known token resolves to its actor, any other is refused. The
authorizer is the static fake with no grant.
"""

import pytest
import svcs

from contracts.coordination import ClaimResult, ConditionalWriteStore
from contracts.operations import ErrorCode, OperationStatus
from contracts.records import RecordStore
from contracts.security import Authenticator, Authorizer
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from infrastructure.coordination import InMemoryConditionalWriteStore
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.fixtures.service_registry import build_fake_service_registry
from tests.fixtures.static_authenticator import FAKE_USER_ACTOR, FAKE_USER_TOKEN

pytestmark = pytest.mark.unit


async def test_fixture_resolves_in_memory_fakes_under_the_contract_keys(service_registry: svcs.Registry) -> None:
    async with svcs.Container(service_registry) as container:
        assert isinstance(await container.aget(RecordStore), InMemoryRecordStore)
        assert isinstance(await container.aget(ConditionalWriteStore), InMemoryConditionalWriteStore)


@pytest.mark.parametrize("attempt", [1, 2])
async def test_each_test_gets_a_fresh_conditional_write_store(service_registry: svcs.Registry, attempt: int) -> None:
    """The same key is NEW in both runs: no state leaks between tests."""
    async with svcs.Container(service_registry) as container:
        store = await container.aget(ConditionalWriteStore)

        assert store.claim("fixture:isolation").result is ClaimResult.NEW


async def test_fixture_configured_systems_default_to_slack_only(service_registry: svcs.Registry) -> None:
    async with svcs.Container(service_registry) as container:
        systems = await container.aget(ConfiguredSystems)

    assert list(systems.tenants()) == [WorkplaceSystem.SLACK]


async def test_configured_tenants_override_the_default() -> None:
    tenants = {WorkplaceSystem.SLACK: "T0123", WorkplaceSystem.GOOGLE: "C0abc"}

    async with build_fake_service_registry(configured_tenants=tenants) as registry, svcs.Container(registry) as container:
        systems = await container.aget(ConfiguredSystems)

    assert dict(systems.tenants()) == tenants


async def test_fixture_authenticator_resolves_the_fake_token_and_refuses_others(service_registry: svcs.Registry) -> None:
    """The static authenticator gives route tests one known caller and refuses every other token."""
    async with svcs.Container(service_registry) as container:
        authenticator = await container.aget(Authenticator)

    accepted = await authenticator.authenticate(FAKE_USER_TOKEN)
    refused = await authenticator.authenticate("any-other-token")

    assert accepted.data == FAKE_USER_ACTOR
    assert refused.status is OperationStatus.UNAUTHORIZED
    assert refused.error_code == ErrorCode.TOKEN_REFUSED


async def test_fixture_authorizer_grants_nothing(service_registry: svcs.Registry) -> None:
    """The fake registry's authorizer denies by default, so a route test grants what it needs explicitly."""
    async with svcs.Container(service_registry) as container:
        authorizer = await container.aget(Authorizer)

    with_actor = await authorizer.require(FAKE_USER_ACTOR, "webhooks.admin")
    without_actor = await authorizer.require(None, "webhooks.admin")

    assert with_actor.error_code == ErrorCode.PERMISSION_DENIED
    assert without_actor.error_code == ErrorCode.CREDENTIALS_MISSING
