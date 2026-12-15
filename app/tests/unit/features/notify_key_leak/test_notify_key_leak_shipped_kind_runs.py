"""The shipped api-key-detected kind through the real inbox processor, handler and adapters.

Only the vendor edges are faked: GC Notify at httpx's transport and Slack at the SDK's post
method. Assertions read what each edge received, what the inbox kept, and every log line.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import svcs
from slack_sdk.web.async_client import AsyncWebClient
from structlog.testing import capture_logs

from capabilities.webhooks.domain.inbox import InboxItem, ItemKind, ItemState, ProtocolDelivery, item_key
from capabilities.webhooks.domain.kinds import AuthTier, Owner, TeamConversation, WebhookInstance
from capabilities.webhooks.schemas import sender_kinds_content_kind
from capabilities.webhooks.service import (
    WebhookExtensionError,
    WebhookExtensions,
    WebhookProcessor,
    initialize_extensions,
    sns_sender_accounts,
)
from capabilities.webhooks.settings import get_webhooks_settings
from capabilities.webhooks.store import RecordInboxStore, inbox_table
from contracts.content import ContentCatalogue
from contracts.i18n.translator import Translator as TranslatorContract
from contracts.languages import LanguagePolicy
from contracts.operations import OperationResult
from contracts.workplace import WorkplaceSystem
from features.notify_key_leak import plugin
from infrastructure.content.in_memory import InMemoryContentCatalogue
from infrastructure.records.in_memory import InMemoryRecordStore
from integrations.notify.settings import get_notify_settings
from integrations.slack.settings import get_slack_settings
from server.services import SvcsServiceScopeOpener
from tests.fixtures.service_registry import build_fake_service_registry
from tests.unit.capabilities.webhooks.sender_kind_fixtures import TOPIC, kinds, sns
from tests.unit.features.notify_key_leak.conftest import KEY, SECRET, SERVICE_ID, Translator, message

pytestmark = pytest.mark.unit

START = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
INSTANCE = WebhookInstance(
    instance_ref="ref-1",
    name="leaks",
    owner=Owner("sre", TeamConversation(WorkplaceSystem.SLACK, "T1", "C-TEAM")),
    auth_tier=AuthTier.LEGACY,
    protocol="aws_sns",
    sender_kinds=("iam-user", "api-key-detected"),
    topic_arns=(TOPIC,),
)


@dataclass
class Edges:
    statuses: list[int] = field(default_factory=list)
    revoked: list[dict[str, Any]] = field(default_factory=list)
    posts: list[dict[str, Any]] = field(default_factory=list)


class _Instances:
    async def by_url_id(self, webhook_id: str) -> OperationResult[WebhookInstance]:
        raise AssertionError("never looked up by URL token")

    async def by_ref(self, instance_ref: str) -> OperationResult[WebhookInstance]:
        return OperationResult.success(data=INSTANCE)


class _Confirmer:
    async def confirm(self, subscribe_url: str) -> OperationResult[None]:
        raise AssertionError("not a subscription")


@pytest.fixture
def edges(monkeypatch: pytest.MonkeyPatch) -> Iterator[Edges]:
    edge = Edges()

    def answer(request: httpx.Request) -> httpx.Response:
        edge.revoked.append(json.loads(request.content))
        return httpx.Response(edge.statuses.pop(0) if edge.statuses else 201, content=request.content)

    async def post(_: AsyncWebClient, **arguments: Any) -> dict[str, Any]:
        edge.posts.append(arguments)
        return {"ok": True, "ts": "1.2"}

    def transport(**_: Any) -> httpx.MockTransport:
        return httpx.MockTransport(answer)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", transport)
    monkeypatch.setattr(AsyncWebClient, "chat_postMessage", post)
    monkeypatch.setenv("NOTIFY__TENANT", json.dumps({"api_url": "https://notify.example.test"}))
    monkeypatch.setenv("NOTIFY__SRE_USER_NAME", "sre-bot-test")
    monkeypatch.setenv("NOTIFY__SRE_CLIENT_SECRET", "x" * 32)
    monkeypatch.setenv("SLACK__BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK__TENANT", json.dumps({"team_id": "T-FAKE-SLACK"}))
    monkeypatch.setenv("NOTIFY_API_KEY_LEAK__CHANNEL_ID", "C0LEAK")
    monkeypatch.setenv("NOTIFY_API_KEY_LEAK__ONCALL_GROUP_ID", "S0GROUP")
    for getter in (get_notify_settings, get_slack_settings):
        getter.cache_clear()
    yield edge
    for getter in (get_notify_settings, get_slack_settings):
        getter.cache_clear()


@dataclass
class World:
    processor: WebhookProcessor
    inbox: RecordInboxStore
    now: list[datetime]

    async def deliver(self, document: dict[str, Any]) -> None:
        await self.processor.ingest(INSTANCE, ProtocolDelivery(delivery_id="m-1", kind=ItemKind.EVENT, document=document))

    async def sweep(self, **later: int) -> None:
        self.now[0] += timedelta(**later)
        await self.processor.sweep()

    async def item(self) -> InboxItem:
        result = await self.inbox.get(item_key("ref-1", "m-1"))
        assert result.data is not None
        return result.data


@dataclass
class _Context:
    """What the extension-point phase hands the capability."""

    services: svcs.Container
    service_scopes: SvcsServiceScopeOpener
    handlers: dict[str, object]

    def collect(self, hook: str) -> dict[str, object]:
        return self.handlers if hook == "register_webhook_handlers" else {}


def _extensions(registry: svcs.Registry, handlers: dict[str, object]) -> WebhookExtensions:
    with svcs.Container(registry) as services:
        return initialize_extensions(_Context(services, SvcsServiceScopeOpener(registry), handlers))


@pytest.fixture
def registry() -> Iterator[svcs.Registry]:
    with build_fake_service_registry() as registry:
        catalogue = InMemoryContentCatalogue()
        for kind in kinds("api-key-detected", "iam-user"):
            catalogue.add(sender_kinds_content_kind(), kind.id, kind)
        registry.register_value(ContentCatalogue, catalogue)
        registry.register_value(TranslatorContract, Translator())
        yield registry


@pytest.fixture
def world(registry: svcs.Registry) -> World:
    now = [START]
    inbox = RecordInboxStore(InMemoryRecordStore(), inbox_table("inbox"))
    with svcs.Container(registry) as services:
        processor = WebhookProcessor(
            inbox=inbox,
            instances=_Instances(),
            catalogue=services.get(ContentCatalogue),
            languages=services.get(LanguagePolicy),
            translator=services.get(TranslatorContract),
            extensions=_extensions(registry, {"notify_key_leak": plugin.register_webhook_handlers()}),
            posters={},
            confirmer=_Confirmer(),
            senders=sns_sender_accounts(),
            settings=get_webhooks_settings(),
            clock=lambda: now[0],
            jitter=lambda: 0.0,
        )
    return World(processor, inbox, now)


def test_the_shipped_kind_without_its_handler_fails_boot_naming_the_kind(registry: svcs.Registry) -> None:
    with pytest.raises(WebhookExtensionError, match="api-key-detected"):
        _extensions(registry, {})


async def test_a_leak_is_revoked_announced_with_the_mention_and_forgotten(world: World, edges: Edges) -> None:
    with capture_logs() as logs:
        await world.deliver(sns(message()))

    assert [body["token"] for body in edges.revoked] == [KEY]
    (post,) = edges.posts
    posted = json.dumps(post, ensure_ascii=False)
    assert post["channel"] == "C0LEAK"
    for fact in ("my_test-key", SERVICE_ID, "<!subteam^S0GROUP>", "notify_key_leak.revoked.title:fr-FR"):
        assert fact in posted
    item = await world.item()
    assert (item.state, item.envelope) == (ItemState.DONE, {})
    assert SECRET not in f"{posted}{logs}{item}"


async def test_an_unlisted_sender_revokes_nothing_in_report_only(world: World, edges: Edges) -> None:
    """With no topic_arns the account list decides; the test configuration lists none, so nothing is revoked or posted whole."""
    unvouched = replace(INSTANCE, topic_arns=())

    await world.processor.ingest(unvouched, ProtocolDelivery(delivery_id="m-1", kind=ItemKind.EVENT, document=sns(message())))

    assert edges.revoked == []
    assert SECRET not in json.dumps(edges.posts)


async def test_another_kind_listed_first_cannot_post_the_leak(world: World, edges: Edges) -> None:
    """The iam-user kind matches this text and shows it whole; the sensitive kind is tried first."""
    await world.deliver(sns(f"IAM User: x {message()}"))

    assert len(edges.revoked) == 1
    assert SECRET not in json.dumps(edges.posts)


async def test_an_outage_is_retried_until_the_key_is_revoked(world: World, edges: Edges) -> None:
    edges.statuses = [503]

    await world.deliver(sns(message()))
    waiting = await world.item()
    await world.sweep(hours=2)

    assert waiting.state is ItemState.RETRY and SECRET in str(waiting.envelope)
    assert len(edges.revoked) == 2
    assert [post["text"].split(":")[0] for post in edges.posts] == [
        "notify_key_leak.retrying.title",
        "notify_key_leak.revoked.title",
    ]
    assert ((await world.item()).state, (await world.item()).envelope) == (ItemState.DONE, {})


@pytest.mark.parametrize("text", ["rotate gcntfy-abc now", message()[:-2]])
async def test_an_unreadable_report_is_announced_and_kept_for_a_replay(world: World, edges: Edges, text: str) -> None:
    with capture_logs() as logs:
        await world.deliver(sns(text))

    assert edges.revoked == []
    assert len(edges.posts) == 1
    assert (await world.item()).state is ItemState.DEAD
    assert SECRET not in f"{logs}{edges.posts}"


async def test_refused_credentials_dead_letter_and_keep_the_report(world: World, edges: Edges) -> None:
    edges.statuses = [401]

    await world.deliver(sns(message()))

    item = await world.item()
    assert item.state is ItemState.DEAD and SECRET in str(item.envelope)
    assert len(edges.posts) == 1
