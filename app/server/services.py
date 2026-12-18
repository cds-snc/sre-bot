"""Host registration of core services in the svcs registry.

Each contracts Protocol the host provides is registered under its own type. The
concrete classes are named here and nowhere else outside infrastructure/.
Entry points resolve services from a container; services receive their
dependencies through their constructors.
"""

import asyncio
import contextlib
import threading
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog
import svcs
from structlog.stdlib import BoundLogger

from capabilities.people.api import CallerResolver, build_caller_resolver
from contracts.configuration import host_info
from contracts.coordination import ConditionalWriteStore
from contracts.languages import LanguagePolicy
from contracts.queue import DeadLetterRedrive, Outbox, QueueService
from contracts.records import RecordStore
from contracts.security import Authenticator, RateLimiter
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, TenantVerifier
from infrastructure.coordination import DynamoDBConditionalWriteStore, get_conditional_write_settings
from infrastructure.queue.settings import get_queue_settings
from infrastructure.queue.sqs import SqsDeadLetterRedrive, SqsQueueService
from infrastructure.rate_limit.aws_iam import ambient_credential_provider
from infrastructure.rate_limit.in_memory import InMemoryRateLimiter
from infrastructure.rate_limit.settings import IN_PROCESS_SCHEME, get_rate_limit_store_settings, uri_scheme
from infrastructure.rate_limit.valkey import ValkeyRateLimiter
from infrastructure.records.service import DynamoDBRecordStore
from infrastructure.security.jwks import get_jwks_manager
from infrastructure.security.settings import get_security_settings
from integrations.aws.client import get_aws_client
from integrations.aws.settings import get_aws_settings
from server.configured_systems import read_configured_systems
from server.languages.policy import ConfiguredLanguagePolicy
from server.languages.settings import get_language_settings
from server.security.authenticator import JwtAuthenticator
from server.security.linking_authenticator import LinkingAuthenticator
from server.security.rate_limited_authenticator import RateLimitedAuthenticator
from server.security.settings import get_rate_limit_settings
from server.tenant_verification import HostTenantVerifier

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class CoreService:
    """One registration: the contract it is resolved by and how to build it.

    build does no network I/O: it constructs the service and validates its
    settings only. It is called with the core services needs names, in that
    order. close, when given, releases a built instance when the registry closes.
    """

    contract: type
    build: Callable[..., object]
    close: Callable[[Any], Awaitable[None]] | None = None
    needs: tuple[type, ...] = ()
    """The contracts passed to build, in order; ServiceResolver passes the building container itself."""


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


def _sqs_client() -> Any:
    # A long poll answers after up to wait_time_seconds, so the read timeout is that plus the usual one.
    read_timeout = get_queue_settings().wait_time_seconds + get_aws_settings().read_timeout_seconds
    return get_aws_client("sqs", read_timeout_seconds=read_timeout)


def _build_queue_service() -> QueueService:
    return SqsQueueService(_sqs_client(), queue_name=get_queue_settings().queue_name)


def _build_dead_letter_redrive() -> DeadLetterRedrive:
    return SqsDeadLetterRedrive(_sqs_client(), dead_letter_queue_name=get_queue_settings().dead_letter_queue_name)


def _build_outbox(records: RecordStore, queue: QueueService) -> Outbox:
    settings = get_queue_settings()
    return Outbox(
        records,
        queue,
        table_name=settings.outbox_table_name,
        sent_ttl_seconds=settings.outbox_sent_ttl_seconds,
        clock=lambda: datetime.now(UTC),
    )


def _build_configured_systems() -> ConfiguredSystems:
    systems = read_configured_systems()
    logger.debug("configured_systems_built", systems=[system.value for system in systems.tenants()])
    return systems


def _build_language_policy() -> LanguagePolicy:
    return ConfiguredLanguagePolicy.from_settings(get_language_settings())


def _build_authenticator(limiter: RateLimiter, resolver: CallerResolver) -> Authenticator:
    # Builds no key-set client: the JWKS warmup stays in the security initialization,
    # and a key set is fetched on the first token. Callers are resolved to people after the
    # token checks and the rate limit, so a refused token never reads the people records.
    authenticator = JwtAuthenticator(get_jwks_manager(), get_security_settings(), host_info().environment)
    return LinkingAuthenticator(RateLimitedAuthenticator(authenticator, limiter, get_rate_limit_settings()), resolver)


def _build_caller_resolver(services: ServiceResolver) -> CallerResolver:
    # One per process, so its retry window is shared by every request; it reads no record at build.
    return build_caller_resolver(services)


def build_replica_rate_limiter() -> RateLimiter:
    """A limiter counting in this process only, for the routes that must not use the shared store."""
    return InMemoryRateLimiter()


def _build_rate_limiter() -> RateLimiter:
    # The configuration phase already refused an unauthenticated network store outside local and ci.
    settings = get_rate_limit_store_settings()
    if uri_scheme(settings.uri) == IN_PROCESS_SCHEME:
        return InMemoryRateLimiter()
    credentials = None
    if settings.identity == "aws_iam":
        credentials = ambient_credential_provider(user_id=settings.user_id, cache_name=settings.cache_name)
    return ValkeyRateLimiter(settings, credential_provider=credentials)


async def _close_rate_limiter(limiter: RateLimiter) -> None:
    await limiter.aclose()


def _build_tenant_verifier() -> TenantVerifier:
    # Reads no settings and builds no client: both are read per verification call.
    return HostTenantVerifier()


CORE_SERVICES: tuple[CoreService, ...] = (
    CoreService(RecordStore, _build_record_store),
    CoreService(ConditionalWriteStore, _build_conditional_write_store),
    CoreService(ConfiguredSystems, _build_configured_systems),
    CoreService(TenantVerifier, _build_tenant_verifier),
    CoreService(LanguagePolicy, _build_language_policy),
    CoreService(CallerResolver, _build_caller_resolver, needs=(ServiceResolver,)),
    CoreService(Authenticator, _build_authenticator, needs=(RateLimiter, CallerResolver)),
    CoreService(RateLimiter, _build_rate_limiter, close=_close_rate_limiter),
    CoreService(QueueService, _build_queue_service),
    CoreService(DeadLetterRedrive, _build_dead_letter_redrive),
    CoreService(Outbox, _build_outbox, needs=(RecordStore, QueueService)),
)


@dataclass(frozen=True)
class RateLimitStoreProbe:
    """The boot probe of the rate-limit store, registered so the registry's close ends it."""

    task: asyncio.Task[None]

    async def cancel(self) -> None:
        """Cancel the probe if it is still running and wait for it to end; its own failure is not raised."""
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await self.task


class _Once:
    """A factory that builds a service on its first call and returns that instance afterwards."""

    def __init__(self, service: CoreService) -> None:
        self._service = service
        self._lock = threading.Lock()
        self._instances: list[object] = []

    def __call__(self, svcs_container: svcs.Container) -> object:
        with self._lock:
            if not self._instances:
                # ServiceResolver is the container building the service, for builders that take the
                # registry; it is used while building only, since the container closes after.
                needs: list[object] = [
                    svcs_container if contract is ServiceResolver else svcs_container.get(contract)
                    for contract in self._service.needs
                ]
                self._instances.append(self._service.build(*needs))
            return self._instances[0]

    def built(self) -> tuple[object, ...]:
        """The instance, once built."""
        with self._lock:
            return tuple(self._instances)


def _closer(once: _Once, close: Callable[[Any], Awaitable[None]]) -> Callable[[], Coroutine[Any, Any, None]]:
    async def on_registry_close() -> None:
        for instance in once.built():
            await close(instance)

    return on_registry_close


def register_core_services(registry: svcs.Registry) -> None:
    """Register every core service; each registry builds its own instances, once, and closes them with it."""
    for service in CORE_SERVICES:
        once = _Once(service)
        on_close = None if service.close is None else _closer(once, service.close)
        registry.register_factory(service.contract, once, on_registry_close=on_close)


async def probe_rate_limit_store(limiter: RateLimiter, logger: BoundLogger) -> None:
    """Probe the rate-limit store once and log rate_limit_store_ready when it answered.

    A failed probe is reported by the limiter itself as rate_limit_store_unavailable.
    """
    if await limiter.probe():
        logger.info("rate_limit_store_ready")


async def initialize_core_services(registry: svcs.Registry, logger: BoundLogger) -> None:
    """Lifecycle phase 2: register the core services, resolve each one once, and start the store probe.

    A factory that raises propagates, so startup stops before the app serves. The
    rate-limit store probe runs in the background and never holds startup.
    """
    log = logger.bind(phase="core_services")
    register_core_services(registry)
    async with svcs.Container(registry) as container:
        for service in CORE_SERVICES:
            await container.aget(service.contract)
            log.debug("core_service_resolved", contract=service.contract.__name__)
        limiter = await container.aget(RateLimiter)
    log.info("core_services_initialized", count=len(CORE_SERVICES))
    # Boot never waits on the store: the probe runs beside startup and only logs.
    # Registered after the limiter, so the registry's close (in reverse order) ends the probe before closing the limiter.
    probe = RateLimitStoreProbe(asyncio.create_task(probe_rate_limit_store(limiter, logger.bind(phase="rate_limit_store_probe"))))
    registry.register_value(RateLimitStoreProbe, probe, on_registry_close=probe.cancel)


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
