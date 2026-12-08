"""Host registration of core services in the svcs registry.

Each contracts Protocol the host provides is registered under its own type. The
concrete classes are named here and nowhere else outside infrastructure/.
Entry points resolve services from a container; services receive their
dependencies through their constructors.
"""

import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

import structlog
import svcs
from structlog.stdlib import BoundLogger

from contracts.configuration import host_info
from contracts.coordination import ConditionalWriteStore
from contracts.languages import LanguagePolicy
from contracts.records import RecordStore
from contracts.security import Authenticator
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, TenantVerifier
from infrastructure.coordination import DynamoDBConditionalWriteStore, get_conditional_write_settings
from infrastructure.records.service import DynamoDBRecordStore
from infrastructure.security.jwks import get_jwks_manager
from infrastructure.security.settings import get_security_settings
from integrations.aws.client import get_aws_client
from server.configured_systems import read_configured_systems
from server.languages.policy import ConfiguredLanguagePolicy
from server.languages.settings import get_language_settings
from server.security.authenticator import JwtAuthenticator
from server.tenant_verification import HostTenantVerifier

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class CoreService:
    """One registration: the contract it is resolved by and how to build it.

    build does no network I/O: it constructs the service and validates its
    settings only.
    """

    contract: type
    build: Callable[[], object]


def _build_record_store() -> RecordStore:
    return DynamoDBRecordStore(get_aws_client("dynamodb"))


def _build_conditional_write_store() -> ConditionalWriteStore:
    settings = get_conditional_write_settings()
    return DynamoDBConditionalWriteStore(
        get_aws_client("dynamodb"),
        table_name=settings.table_name,
        record_ttl_seconds=settings.record_ttl_seconds,
        in_progress_ttl_seconds=settings.in_progress_ttl_seconds,
    )


def _build_configured_systems() -> ConfiguredSystems:
    systems = read_configured_systems()
    logger.debug("configured_systems_built", systems=[system.value for system in systems.tenants()])
    return systems


def _build_language_policy() -> LanguagePolicy:
    return ConfiguredLanguagePolicy.from_settings(get_language_settings())


def _build_authenticator() -> Authenticator:
    # Builds no key-set client: the JWKS warmup stays in the security initialization,
    # and a key set is fetched on the first token.
    return JwtAuthenticator(get_jwks_manager(), get_security_settings(), host_info().environment)


def _build_tenant_verifier() -> TenantVerifier:
    # Reads no settings and builds no client: both are read per verification call.
    return HostTenantVerifier()


CORE_SERVICES: tuple[CoreService, ...] = (
    CoreService(RecordStore, _build_record_store),
    CoreService(ConditionalWriteStore, _build_conditional_write_store),
    CoreService(ConfiguredSystems, _build_configured_systems),
    CoreService(TenantVerifier, _build_tenant_verifier),
    CoreService(LanguagePolicy, _build_language_policy),
    CoreService(Authenticator, _build_authenticator),
)


def _once(build: Callable[[], object]) -> Callable[[], object]:
    """Return a factory that builds on its first call and returns that instance afterwards."""
    lock = threading.Lock()
    instances: list[object] = []

    def factory() -> object:
        with lock:
            if not instances:
                instances.append(build())
            return instances[0]

    return factory


def register_core_services(registry: svcs.Registry) -> None:
    """Register every core service; each registry builds its own instances, once."""
    for service in CORE_SERVICES:
        registry.register_factory(service.contract, _once(service.build))


async def initialize_core_services(registry: svcs.Registry, logger: BoundLogger) -> None:
    """Lifecycle phase 2: register the core services and resolve each one once.

    A factory that raises propagates, so startup stops before the app serves.
    """
    log = logger.bind(phase="core_services")
    register_core_services(registry)
    async with svcs.Container(registry) as container:
        for service in CORE_SERVICES:
            await container.aget(service.contract)
            log.debug("core_service_resolved", contract=service.contract.__name__)
    log.info("core_services_initialized", count=len(CORE_SERVICES))


class SvcsServiceScopeOpener:
    """Opens one svcs container per invocation for non-HTTP entry points.

    The only place a container is opened for Slack handlers and jobs. Each
    create_scope() builds its own container, so worker threads never share one, and the
    container is closed on exit, including when the body raises.
    """

    def __init__(self, registry: svcs.Registry) -> None:
        self._registry = registry

    def create_scope(self) -> AbstractContextManager[ServiceResolver]:
        """Return a fresh container; it is its own resolver and closes itself on exit."""
        return svcs.Container(self._registry)
