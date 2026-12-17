"""The host's queue wiring: handler collection from plugins, the run switch, and the relay job.

Plugins are module stubs registered on a real pluggy manager with the host's hookspecs. The
queue is the in-memory fake and the claims are in-memory, passed in, so no AWS client is
built. Assertions read what the collection returns, whether the queue was polled, and which
jobs a recording registry received.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from types import ModuleType

import pluggy
import pytest
import structlog
from structlog.testing import capture_logs

from contracts.coordination import IdempotencyStore, ReadFailurePolicy
from contracts.operations import OperationResult
from contracts.plugins.hookspecs import FeatureLifecycleSpecs
from contracts.plugins.namespace import PLUGIN_NAMESPACE, hookimpl
from contracts.queue import DuplicateQueueHandlerError, QueueHandlerRegistry, QueueMessage
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.queue.in_memory import InMemoryQueue
from infrastructure.queue.settings import QueueSettings
from server.plugins.queue_handlers import collect_queue_handlers
from server.queue_host import register_queue_jobs, start_queue_host

pytestmark = pytest.mark.unit

_TYPE = "tests.queue.ping.v1"


async def _handler(message: QueueMessage) -> OperationResult[None]:
    return OperationResult.success()


def _plugin(message_type: str) -> ModuleType:
    @hookimpl
    def register_queue_handlers(registry: QueueHandlerRegistry) -> None:
        registry.register(message_type=message_type, claim_prefix="tests:ping", handler=_handler)

    plugin = ModuleType("fake_plugin")
    plugin.register_queue_handlers = register_queue_handlers  # type: ignore[attr-defined]
    return plugin


def _manager(**plugins: ModuleType) -> pluggy.PluginManager:
    pm = pluggy.PluginManager(PLUGIN_NAMESPACE)
    pm.add_hookspecs(FeatureLifecycleSpecs)
    for name, plugin in plugins.items():
        pm.register(plugin, name=name)
    return pm


def _collector():  # type: ignore[no-untyped-def]
    return lambda: collect_queue_handlers(_manager(one=_plugin(_TYPE)), structlog.get_logger())


def _claims() -> IdempotencyStore:
    store = InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=120)
    return IdempotencyStore(store, read_failure_policy=ReadFailurePolicy.FAIL_CLOSED)


class _CountingQueue(InMemoryQueue):
    receives = 0

    def receive(self, *, max_messages: int, wait_seconds: int):  # type: ignore[override]
        self.receives += 1
        return super().receive(max_messages=max_messages, wait_seconds=wait_seconds)


class _RecordingRegistry:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, timedelta, timedelta | None]] = []

    @property
    def service_scopes(self):  # type: ignore[no-untyped-def]
        raise AssertionError("not opened at registration")

    def register_interval(self, *, job_name, every, job, lease_ttl=None, run_at_start=False):  # type: ignore[no-untyped-def]
        self.jobs.append((job_name, every, lease_ttl))

    def register_daily(self, *, job_name, schedule, job, lease_ttl=None):  # type: ignore[no-untyped-def]
        raise AssertionError("the relay is an interval job")


def test_handlers_from_every_plugin_are_collected():
    table = collect_queue_handlers(_manager(one=_plugin(_TYPE), two=_plugin("tests.queue.pong.v1")), structlog.get_logger())

    assert table.types() == frozenset({_TYPE, "tests.queue.pong.v1"})


def test_two_plugins_registering_one_type_stop_the_startup():
    with capture_logs() as captured, pytest.raises(DuplicateQueueHandlerError):
        collect_queue_handlers(_manager(one=_plugin(_TYPE), two=_plugin(_TYPE)), structlog.get_logger())

    (failed,) = [event for event in captured if event["event"] == "plugin_boot_failed"]
    assert failed["plugin"] == "two"


async def test_with_the_queue_disabled_nothing_polls():
    queue = _CountingQueue()

    host = start_queue_host(QueueSettings(enabled=False), _collector(), lambda: queue, _claims, structlog.get_logger())
    await asyncio.sleep(0.05)

    assert host is None
    assert queue.receives == 0


async def test_with_the_queue_enabled_the_host_polls_and_handles():
    queue = _CountingQueue()
    queue.send(QueueMessage(id="ping:1", source="tests.queue", type=_TYPE, subject="item:1", time=datetime.now(UTC)))

    host = start_queue_host(
        QueueSettings(enabled=True, wait_time_seconds=1), _collector(), lambda: queue, _claims, structlog.get_logger()
    )
    assert host is not None
    await asyncio.sleep(0.05)
    await host.stop()

    assert queue.receives >= 1
    assert queue.receive(max_messages=10, wait_seconds=0).data == ()


def test_the_relay_is_registered_only_with_the_queue_enabled():
    disabled, enabled = _RecordingRegistry(), _RecordingRegistry()

    register_queue_jobs(disabled, QueueSettings(enabled=False))
    register_queue_jobs(enabled, QueueSettings(enabled=True, relay_interval_seconds=30))

    assert disabled.jobs == []
    assert enabled.jobs == [("queue_outbox_relay", timedelta(seconds=30), timedelta(seconds=30))]
