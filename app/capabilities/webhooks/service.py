"""Webhooks application services: the extension point, ingest and processing.

``initialize_extensions`` runs once, in the host's extension-point phase. Every contributed
value comes from another plugin, so each is validated, and a bad one fails boot naming the
plugin. The returned ``WebhookExtensions`` is read at runtime; no pluggy hook is called after
startup (decisions/plugins.md).

``WebhookProcessor`` is the data plane after a protocol verified and decoded a delivery
(decisions/webhooks.md 3 Pipeline): it persists the item (the conditional insert is the
dedupe), processes it inline within the deadline, and leaves anything unfinished to the
sweeper. The inbox is the one retry point: a post is never retried in process, and a
platform's ``retry_after`` sets the item's next attempt (decisions/outbound-clients.md). Each
finished target is recorded on the item, so a retry repeats none of them.

``WebhookAdminService`` is the control plane, the one writer of instances besides the transitional
writers decisions/webhooks.md Migration tolerates: reads, guarded writes and replay, each write audited.

``observe_delivery`` records on an instance what a delivery the legacy route answered showed,
so protocols are learned from traffic (decisions/webhooks.md section 10).
"""

import asyncio
import json
import math
import random
import re
import threading
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from functools import lru_cache, partial
from types import MappingProxyType
from typing import Any

import structlog

from capabilities.audit.api import (
    AuditCaller,
    AuditEvent,
    AuditOutcome,
    AuditSurface,
    AuditTarget,
    AuditTrail,
    build_audit_trail,
)
from capabilities.webhooks.domain.admin import (
    DISABLE_ACTION,
    ENABLE_ACTION,
    DeliveryView,
    InstanceField,
    InstanceObservations,
    InstancePage,
    InstancePatch,
    InstanceRecord,
    PatchRules,
    RevisionMatch,
    decode_page_token,
    delivery_id_of,
    delivery_view,
    encode_page_token,
    patch_problem,
    patched,
)
from capabilities.webhooks.domain.events import EventType, InboundEvent, JsonDocument
from capabilities.webhooks.domain.extensions import EventAction, EventConsumer, EventContext, EventHandler, StepLog
from capabilities.webhooks.domain.inbox import (
    REPLAYABLE_STATES,
    DeliveryOutcome,
    InboxItem,
    ItemKind,
    ItemState,
    ProtocolDelivery,
    claimable,
    claimed,
    consume_target,
    emptied,
    finished,
    handler_target,
    item_key,
    new_item,
    next_retry_at,
    post_target,
    recorded_steps,
    replayed,
    retry_scheduled,
    step_target,
    with_target_done,
)
from capabilities.webhooks.domain.interpret import Delivery, Matched, RenderFailed, Suppressed, Unmatched, interpret
from capabilities.webhooks.domain.kinds import (
    AWS_SNS_PROTOCOL,
    PASSTHROUGH_PROTOCOL,
    UNSIGNED_PROTOCOLS,
    Destination,
    InstanceState,
    SenderKind,
    WebhookInstance,
    first_match,
    resolve_kinds,
)
from capabilities.webhooks.domain.legacy_admin import UNREFERENCED as LEGACY_UNREFERENCED
from capabilities.webhooks.domain.legacy_admin import legacy_admin_event, slack_audit_caller
from capabilities.webhooks.domain.messages import (
    FallbackMessage,
    OutboundMessage,
    PassthroughMessage,
    channel_message,
    fallback_body,
)
from capabilities.webhooks.domain.observation import (
    DeliverySeen,
    DeliveryShape,
    checked_topic_arn,
    media_class,
    plan_observation,
)
from capabilities.webhooks.domain.sns import is_sns_host_url
from capabilities.webhooks.domain.sns_senders import SenderSnapshot, SenderVerdict, SnsSenderPolicy
from capabilities.webhooks.interfaces import (
    ChannelPoster,
    DeliveryPoster,
    InboxStore,
    InstanceRecords,
    SubscriptionConfirmer,
    WebhookAdmin,
    WebhookStore,
)
from capabilities.webhooks.schemas import HANDLER_ID_PATTERN, sender_kinds_content_kind
from capabilities.webhooks.settings import WebhooksSettings, get_webhooks_settings
from capabilities.webhooks.store import INSTANCE_REF, instances_table
from contracts.content import ContentCatalogue
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.operations import OperationResult, OperationStatus
from contracts.operations.codes import ErrorCode
from contracts.plugins.extension_points import ExtensionPointContext
from contracts.records import RecordStore, RecordTable
from contracts.security import ActorKind, ActorReference
from contracts.services import ServiceResolver, ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem

logger = structlog.get_logger()

CONSUMERS_HOOK = "register_webhook_consumers"
HANDLERS_HOOK = "register_webhook_handlers"
# Event types a consumer may receive; slack.passthrough is opaque platform JSON with nothing typed to read.
CONSUMABLE_TYPES = frozenset({EventType.ALERT, EventType.NOTIFICATION})
_HANDLER_ID = re.compile(HANDLER_ID_PATTERN)
FALLBACK_HEADER_KEY = "webhooks.fallback.header"


class WebhookExtensionError(RuntimeError):
    """A contribution to the webhooks extension point is invalid; boot stops naming its source."""


@dataclass(frozen=True)
class RegisteredConsumer:
    """A consumer and the entry-point name of the plugin that contributed it."""

    plugin: str
    consumer: EventConsumer


@dataclass(frozen=True)
class WebhookExtensions:
    """The consumers and handlers collected at startup, read on every delivery."""

    consumers: Mapping[EventType, tuple[RegisteredConsumer, ...]]
    handlers: Mapping[str, EventHandler]
    service_scopes: ServiceScopeOpener

    def consumers_for(self, event_type: EventType) -> tuple[RegisteredConsumer, ...]:
        """The consumers of ``event_type``, in plugin load order."""
        return self.consumers.get(event_type, ())

    def handler(self, handler_id: str) -> EventHandler | None:
        """The handler a sender kind names, or None."""
        return self.handlers.get(handler_id)

    def actions_for(self, event: InboundEvent, languages: Sequence[str]) -> tuple[EventAction, ...]:
        """Gather the consumers' actions for ``event``; an action outside its plugin's namespace is dropped."""
        gathered: list[EventAction] = []
        for registered in self.consumers_for(event.type):
            for action in registered.consumer.actions(event, languages):
                if action.action_id.startswith(f"{registered.plugin}."):
                    gathered.append(action)
                else:
                    logger.warning("webhook_action_dropped", plugin=registered.plugin, reason="outside_namespace")
        return tuple(gathered)


def initialize_extensions(context: ExtensionPointContext) -> WebhookExtensions:
    """Collect and validate the contributions, then check the content's handler names against them."""
    consumers = _consumers(context.collect(CONSUMERS_HOOK))
    handlers = _handlers(context.collect(HANDLERS_HOOK))
    _check_kind_handlers(context.services.get(ContentCatalogue), handlers)
    return WebhookExtensions(
        consumers=MappingProxyType({event_type: tuple(entries) for event_type, entries in consumers.items()}),
        handlers=MappingProxyType(handlers),
        service_scopes=context.service_scopes,
    )


def _contributions(plugin: str, result: object, hook: str) -> Sequence[object]:
    if isinstance(result, (str, bytes)) or not isinstance(result, Sequence):
        raise WebhookExtensionError(f"webhook_contribution_invalid: plugin {plugin!r} returned no sequence from {hook}")
    return result


def _consumers(results: Mapping[str, object]) -> dict[EventType, list[RegisteredConsumer]]:
    by_type: dict[EventType, list[RegisteredConsumer]] = {}
    for plugin, result in results.items():
        for consumer in _contributions(plugin, result, CONSUMERS_HOOK):
            if not isinstance(consumer, EventConsumer):
                raise WebhookExtensionError(
                    f"webhook_consumer_invalid: plugin {plugin!r} contributed a value that is not an EventConsumer"
                )
            event_types = consumer.event_types
            if not isinstance(event_types, frozenset) or not event_types or not event_types <= CONSUMABLE_TYPES:
                raise WebhookExtensionError(
                    f"webhook_consumer_event_types_invalid: plugin {plugin!r} names {sorted(map(str, event_types))}; "
                    f"a consumer names one or more of {sorted(CONSUMABLE_TYPES)}"
                )
            for event_type in sorted(event_types):
                by_type.setdefault(event_type, []).append(RegisteredConsumer(plugin, consumer))
    return by_type


def _handlers(results: Mapping[str, object]) -> dict[str, EventHandler]:
    handlers: dict[str, EventHandler] = {}
    owners: dict[str, str] = {}
    for plugin, result in results.items():
        for handler in _contributions(plugin, result, HANDLERS_HOOK):
            if not isinstance(handler, EventHandler):
                raise WebhookExtensionError(
                    f"webhook_handler_invalid: plugin {plugin!r} contributed a value that is not an EventHandler"
                )
            handler_id = handler.handler_id
            if not isinstance(handler_id, str) or not _HANDLER_ID.fullmatch(handler_id):
                raise WebhookExtensionError(
                    f"webhook_handler_id_invalid: plugin {plugin!r} contributed a handler without a dotted id"
                )
            if handler_id in owners:
                raise WebhookExtensionError(
                    f"webhook_handler_duplicate: {handler_id!r} is registered by plugins {owners[handler_id]!r} and {plugin!r}"
                )
            owners[handler_id] = plugin
            handlers[handler_id] = handler
    return handlers


def _check_kind_handlers(catalogue: ContentCatalogue, handlers: Mapping[str, EventHandler]) -> None:
    unknown = sorted(
        kind_id
        for kind_id, kind in catalogue.items(sender_kinds_content_kind()).items()
        if kind.handler is not None and kind.handler not in handlers
    )
    if unknown:
        raise WebhookExtensionError(f"webhook_kind_handler_unknown: sender kinds {unknown} name a handler no plugin registered")


def poster_for(
    posters: Mapping[WorkplaceSystem, ChannelPoster], destination: Destination, event_type: EventType | None
) -> ChannelPoster | None:
    """The poster for ``destination``'s system, or None when that system has none.

    ``slack.passthrough`` is Slack-shaped JSON, so only a Slack destination receives it.
    """
    if event_type is EventType.SLACK_PASSTHROUGH and destination.system is not WorkplaceSystem.SLACK:
        return None
    return posters.get(destination.system)


def fallback_message(
    translator: Translator, languages: Sequence[str], *, source: str, decoded: JsonDocument, limit: int
) -> FallbackMessage:
    """The fallback rendering: the bot's header in ``languages`` over the decoded message, cut to ``limit``."""
    header = MultilingualText.of(languages, lambda language: translator.translate(FALLBACK_HEADER_KEY, language))
    return FallbackMessage(header=header, source=source, body=fallback_body(decoded, limit))


class IngestOutcome(StrEnum):
    """What persisting a delivery came to; the route answers each."""

    PERSISTED = "persisted"
    DUPLICATE = "duplicate"
    UNAVAILABLE = "unavailable"
    TOO_LARGE = "too_large"


@dataclass
class _Run:
    """One attempt's progress over an item it owns."""

    item: InboxItem
    lost: bool = False
    transient: bool = False
    retry_after: float | None = None
    permanent: list[str] = field(default_factory=list)
    render_problem: DeliveryOutcome | None = None
    kind_id: str | None = None
    sensitive: bool = False

    def wait_at_least(self, retry_after: float | None) -> None:
        self.transient = True
        if retry_after is not None:
            self.retry_after = max(self.retry_after or 0.0, retry_after)


class _ItemSteps(StepLog):
    """The steps of one target, recorded on the item under the attempt's owner token."""

    def __init__(self, inbox: InboxStore, run: _Run, target: str) -> None:
        self._inbox = inbox
        self._run = run
        self._target = target

    @property
    def steps(self) -> frozenset[str]:
        """The steps on the item as this attempt holds it."""
        return recorded_steps(self._run.item, self._target)

    async def record(self, name: str) -> bool:
        """Write the step with a guarded update; a lost guard stops the attempt."""
        if self._run.lost:
            return False
        progressed = with_target_done(self._run.item, step_target(self._target, name))
        written = await self._inbox.replace(self._run.item, progressed)
        if written.is_success and written.data is None:
            self._run.lost = True
            return False
        if not written.is_success:
            logger.warning("webhook_progress_not_recorded", instance_ref=self._run.item.instance_ref)
            return False
        self._run.item = progressed
        return True


class WebhookProcessor:
    """Persists deliveries and processes inbox items, inline and from the sweeper."""

    def __init__(
        self,
        *,
        inbox: InboxStore,
        instances: WebhookStore,
        catalogue: ContentCatalogue,
        languages: LanguagePolicy,
        translator: Translator,
        extensions: WebhookExtensions,
        posters: Mapping[WorkplaceSystem, ChannelPoster],
        confirmer: SubscriptionConfirmer,
        senders: SenderAccounts,
        settings: WebhooksSettings,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_token: Callable[[], str] = lambda: uuid.uuid4().hex,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self._inbox = inbox
        self._instances = instances
        self._catalogue = catalogue
        self._languages = languages
        self._translator = translator
        self._extensions = extensions
        self._posters = posters
        self._confirmer = confirmer
        self._settings = settings
        self._senders = senders
        self._clock = clock
        self._new_token = new_token
        self._jitter = jitter

    @property
    def _lease_seconds(self) -> int:
        return math.ceil(self._settings.inline_processing_deadline_seconds) + self._settings.processing_lease_margin_seconds

    async def ingest(self, instance: WebhookInstance, delivery: ProtocolDelivery) -> IngestOutcome:
        """Persist ``delivery`` as an inbox item, then process it inline within the deadline.

        Only a confirmed insert counts: any other store outcome is UNAVAILABLE, and nothing
        is processed (fail closed). The outcome never depends on how processing went.
        """
        envelope = json.dumps(delivery.document, ensure_ascii=False, separators=(",", ":")).encode()
        if len(envelope) > self._settings.max_envelope_bytes:
            return IngestOutcome.TOO_LARGE
        item = new_item(
            instance.instance_ref,
            instance.protocol,
            delivery,
            now=self._clock(),
            owner=self._new_token(),
            lease_seconds=self._lease_seconds,
            ttl_seconds=self._settings.inbox_ttl_seconds,
        )
        inserted = await self._inbox.insert(item)
        if not inserted.is_success:
            return IngestOutcome.UNAVAILABLE
        log = logger.bind(instance_ref=instance.instance_ref, protocol=instance.protocol, item_kind=item.kind.value)
        if inserted.data is not True:
            log.info("webhook_duplicate")
            return IngestOutcome.DUPLICATE
        log.info("webhook_received", fingerprint=list(item.fingerprint))
        await self._attempt(item, instance)
        return IngestOutcome.PERSISTED

    async def sweep(self) -> int:
        """Take due items, under their old owner's token, and process each; return how many were taken."""
        now = self._clock()
        due = await self._inbox.due(now, self._settings.sweeper_batch_size)
        if not due.is_success or due.data is None:
            logger.warning("webhook_sweep_skipped", reason="inbox_unavailable")
            return 0
        taken = 0
        for listed in due.data:
            fresh = await self._inbox.get(listed.key)
            if not fresh.is_success or fresh.data is None or not claimable(fresh.data, now):
                continue
            item = fresh.data
            if item.attempts >= self._settings.retry_max_attempts:
                await self._dead(item, reason=DeliveryOutcome.ATTEMPTS)
                continue
            instance = await self._instances.by_ref(item.instance_ref)
            if instance.status is OperationStatus.NOT_FOUND:
                await self._dead(item, reason=DeliveryOutcome.INSTANCE_NOT_FOUND)
                continue
            if not instance.is_success or instance.data is None:
                continue
            if instance.data.state is InstanceState.DISABLED:
                await self._dead(item, reason=DeliveryOutcome.INSTANCE_DISABLED)
                continue
            owned = claimed(item, owner=self._new_token(), now=now, lease_seconds=self._lease_seconds)
            result = await self._inbox.replace(item, owned)
            if result.data is None:
                continue
            taken += 1
            await self._attempt(owned, instance.data)
        return taken

    async def _attempt(self, item: InboxItem, instance: WebhookInstance) -> None:
        """Process ``item`` within the deadline; an unfinished attempt keeps its lease for the sweeper."""
        log = logger.bind(instance_ref=item.instance_ref, attempt=item.attempts)
        try:
            async with asyncio.timeout(self._settings.inline_processing_deadline_seconds):
                await self.process(item, instance)
        except TimeoutError:
            log.warning("webhook_processing_deadline")
        except Exception:
            # The boundary of one attempt: the item stays leased and the sweeper retries it.
            log.exception("webhook_processing_failed")

    async def process(self, item: InboxItem, instance: WebhookInstance) -> None:
        """Run ``item``'s work once under its owner token and record the outcome."""
        run = _Run(item)
        match item.kind:
            case ItemKind.SUBSCRIPTION_CONFIRMATION:
                await self._confirm(run)
            case ItemKind.UNSUBSCRIBE_CONFIRMATION:
                logger.info("webhook_sns_unsubscribed", instance_ref=item.instance_ref)
            case ItemKind.EVENT:
                await self._deliver(run, instance)
        await self._settle(run)

    async def _confirm(self, run: _Run) -> None:
        if run.item.subscribe_url is None:
            run.permanent.append("confirm")
            return
        result = await self._confirmer.confirm(run.item.subscribe_url)
        if result.status is OperationStatus.TRANSIENT_ERROR:
            run.wait_at_least(result.retry_after)
        elif not result.is_success:
            run.permanent.append("confirm")
        else:
            logger.info("webhook_sns_subscription_confirmed", instance_ref=run.item.instance_ref)

    def _kinds(self, instance: WebhookInstance) -> tuple[SenderKind, ...]:
        catalogue = self._catalogue.items(sender_kinds_content_kind())
        kinds, skipped = resolve_kinds(instance, catalogue, max_kinds=self._settings.max_kinds_per_instance)
        if skipped:
            logger.warning("webhook_kinds_skipped", instance_ref=instance.instance_ref, kinds=list(skipped))
        if instance.protocol in UNSIGNED_PROTOCOLS:
            refused = [kind.id for kind in kinds if kind.handler is not None]
            if refused:
                logger.warning(
                    "webhook_kinds_skipped",
                    instance_ref=instance.instance_ref,
                    kinds=refused,
                    reason="handler_on_unsigned_protocol",
                )
            return tuple(kind for kind in kinds if kind.handler is None)
        return kinds

    def _message(
        self, run: _Run, instance: WebhookInstance, kinds: Sequence[SenderKind], destination: Destination
    ) -> tuple[EventType | None, OutboundMessage] | None:
        """What to post to ``destination``, or None when the matched kind posts nothing."""
        languages = self._languages.shared_languages(
            system=destination.system, tenant=destination.tenant, conversation_id=destination.conversation_id
        )
        interpretation = interpret(
            kinds, run.item.envelope, self._delivery(run.item, instance), languages=languages, limits=self._settings.limits()
        )
        match interpretation:
            case Matched(kind=kind, event=event):
                offers = destination.triage and not kind.sensitive
                actions = self._extensions.actions_for(event, languages) if offers else ()
                return event.type, channel_message(event, actions=actions, mentions=kind.mentions)
            case Suppressed():
                return None
            case Unmatched() if instance.protocol == PASSTHROUGH_PROTOCOL:
                message = run.item.envelope if isinstance(run.item.envelope, Mapping) else {}
                return EventType.SLACK_PASSTHROUGH, PassthroughMessage(message)
            case Unmatched():
                run.render_problem = DeliveryOutcome.UNMATCHED
            case RenderFailed(kind_id=kind_id, field=field_name, reason=reason):
                if run.render_problem is None:
                    logger.warning(
                        "webhook_render_failed",
                        instance_ref=instance.instance_ref,
                        kind_id=kind_id,
                        field=field_name,
                        reason=reason,
                    )
                run.render_problem, run.kind_id = DeliveryOutcome.RENDER_FAILED, kind_id
        fallback = fallback_message(
            self._translator, languages, source=instance.name, decoded=run.item.envelope, limit=self._settings.max_render_chars
        )
        return None, replace(fallback, body="") if run.sensitive else fallback

    @staticmethod
    def _delivery(item: InboxItem, instance: WebhookInstance) -> Delivery:
        return Delivery(
            event_id=item.delivery_id, instance_ref=item.instance_ref, instance_name=instance.name, received_at=item.received_at
        )

    async def _deliver(self, run: _Run, instance: WebhookInstance) -> None:
        kinds = self._kinds(instance)
        matched = first_match(kinds, run.item.envelope)
        run.sensitive = matched is not None and matched.sensitive
        sessions: dict[WorkplaceSystem, DeliveryPoster] = {}
        for destination in instance.destinations:
            target = post_target(destination)
            if target in run.item.done_targets:
                continue
            planned = self._message(run, instance, kinds, destination)
            if planned is None:
                continue
            event_type, message = planned
            poster = poster_for(self._posters, destination, event_type)
            if poster is None:
                logger.warning(
                    "webhook_destination_skipped",
                    instance_ref=instance.instance_ref,
                    system=destination.system.value,
                    reason="no_poster",
                )
                continue
            session = sessions.get(destination.system)
            if session is None:
                session = sessions[destination.system] = poster.for_delivery()
            result = await session.post(destination, message)
            if not await self._record(run, target, result):
                return
        if run.render_problem is DeliveryOutcome.UNMATCHED:
            logger.info("webhook_unmatched", instance_ref=instance.instance_ref, protocol=instance.protocol)
        if kinds:
            await self._features(run, instance, kinds)

    async def _record(self, run: _Run, target: str, result: OperationResult[Any]) -> bool:
        """Record a target's result; False when the item was taken over and the attempt must stop."""
        if result.status is OperationStatus.TRANSIENT_ERROR:
            run.wait_at_least(result.retry_after)
            return True
        if not result.is_success:
            logger.warning(
                "webhook_target_failed",
                instance_ref=run.item.instance_ref,
                target=target.split(":", 1)[0],
                error_code=result.error_code,
            )
            run.permanent.append(target)
            return True
        progressed = with_target_done(run.item, target)
        written = await self._inbox.replace(run.item, progressed)
        if written.is_success and written.data is None:
            run.lost = True
            return False
        if written.is_success:
            run.item = progressed
        else:
            logger.warning("webhook_progress_not_recorded", instance_ref=run.item.instance_ref)
        return True

    async def _features(self, run: _Run, instance: WebhookInstance, kinds: Sequence[SenderKind]) -> None:
        """Hand the event to the consumers of its type and to the kind's handler, each once.

        A sensitive kind's event reaches its handler only, and a handler runs only for a sender
        the instance vouches for (``_handler_sender_vouched``).
        """
        languages = self._languages.reply_languages(None)
        interpretation = interpret(
            kinds, run.item.envelope, self._delivery(run.item, instance), languages=languages, limits=self._settings.limits()
        )
        if not isinstance(interpretation, Matched):
            return
        event, kind = interpretation.event, interpretation.kind
        calls: list[tuple[str, Callable[[EventContext], Awaitable[OperationResult[None]]]]] = []
        if not kind.sensitive:
            calls += [
                (consume_target(registered.plugin), partial(registered.consumer.consume, event))
                for registered in self._extensions.consumers_for(event.type)
            ]
        handler = self._extensions.handler(kind.handler) if kind.handler else None
        if handler is not None and kind.handler is not None:
            if self._handler_sender_vouched(run.item.envelope, instance):
                calls.append((handler_target(kind.handler), partial(handler.handle, event)))
            else:
                _security_audit.warning(
                    "webhook_handler_skipped",
                    instance_ref=instance.instance_ref,
                    handler=kind.handler,
                    reason="sender_unlisted",
                )
        for target, call in calls:
            if target in run.item.done_targets:
                continue
            context = EventContext(
                item_id=run.item.key,
                service_scopes=self._extensions.service_scopes,
                step_log=_ItemSteps(self._inbox, run, target),
            )
            try:
                result = await call(context)
            except Exception:
                logger.exception("webhook_feature_failed", instance_ref=instance.instance_ref, target=target)
                run.wait_at_least(None)
                continue
            if run.lost or not await self._record(run, target, result):
                return

    def _handler_sender_vouched(self, envelope: object, instance: WebhookInstance) -> bool:
        """False for an SNS event from an unlisted account while the instance has no topic_arns.

        A handler acts on a message's content, so it requires a listed account in either mode
        (decisions/security.md Webhooks); report_only delivers such a notification, so the topic is
        checked again here. A set topic_arns already vouched for the topic when it was decoded.
        """
        if instance.protocol != AWS_SNS_PROTOCOL or instance.topic_arns:
            return True
        topic_arn = envelope.get("TopicArn") if isinstance(envelope, Mapping) else None
        return self._senders.current().subscription(topic_arn) is SenderVerdict.LISTED

    async def _settle(self, run: _Run) -> None:
        if run.lost:
            return
        item = run.item
        if run.transient:
            if item.attempts >= self._settings.retry_max_attempts:
                await self._dead(item, reason=DeliveryOutcome.ATTEMPTS, kind_id=run.kind_id)
                return
            retry_at = next_retry_at(
                self._clock(),
                attempts=item.attempts,
                retry_after=run.retry_after,
                base_seconds=self._settings.retry_base_seconds,
                max_seconds=self._settings.retry_max_seconds,
                random=self._jitter,
            )
            await self._inbox.replace(item, retry_scheduled(item, retry_at=retry_at, error=DeliveryOutcome.TRANSIENT))
        elif run.permanent:
            await self._dead(item, reason=DeliveryOutcome.PERMANENT, kind_id=run.kind_id)
        elif run.render_problem is not None:
            await self._inbox.replace(item, finished(item, ItemState.RENDER_FAILED, error=run.render_problem))
        else:
            done = finished(item, ItemState.DONE)
            await self._inbox.replace(item, emptied(done) if run.sensitive else done)

    async def _dead(self, item: InboxItem, *, reason: DeliveryOutcome, kind_id: str | None = None) -> None:
        result = await self._inbox.replace(item, finished(item, ItemState.DEAD, error=reason))
        if result.data is not None:
            logger.error(
                "webhook_dead_lettered", instance_ref=item.instance_ref, kind_id=kind_id, attempts=item.attempts, reason=reason
            )


_INSTANCE_TARGET = "webhook_instance"
UPDATE_ACTION = "webhooks.instance.update"
REPLAY_ACTION = "webhooks.delivery.replay"
_CHANGED = "the instance changed since it was read"
_CONFLICT = "the target kept changing while it was written; read it and try again"
_ITEM_CHANGED = "the delivery kept changing while it was replayed; read it and try again"


@dataclass(frozen=True)
class _Refusal:
    code: ErrorCode
    message: str


type _Plan = tuple[InstanceRecord, frozenset[InstanceField]] | _Refusal | None


def _relay[T](result: OperationResult[Any]) -> OperationResult[T]:
    return OperationResult.error(
        result.status, result.message or "the webhook store refused", result.error_code, result.retry_after
    )


def _invalid[T](message: str) -> OperationResult[T]:
    return OperationResult.permanent_error(message, ErrorCode.INVALID_REQUEST)


class WebhookAdminService(WebhookAdmin):
    """The control plane over the instances table and the inbox (decisions/webhooks.md 5b).

    Every write reads the record, checks it, then writes the changed fields with the next revision and
    a write id of its own, guarded on the revision read. A write that names a revision gets one attempt,
    so a lost guard is PRECONDITION_FAILED; one that names none reads and plans again on a lost guard, up
    to ``admin_write_attempts``, then answers WRITE_CONFLICT (decisions/outbound-clients.md, optimistic-
    concurrency recompute). A refusal after the caller was authorized is audited with the revision read;
    an applied write with the revision written. A failed audit record is logged by the trail and never
    undoes the change.
    """

    def __init__(
        self,
        *,
        instances: InstanceRecords,
        inbox: InboxStore,
        audit: AuditTrail,
        catalogue: ContentCatalogue,
        systems: ConfiguredSystems,
        settings: WebhooksSettings,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_write_id: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self._instances = instances
        self._inbox = inbox
        self._audit = audit
        self._catalogue = catalogue
        self._systems = systems
        self._settings = settings
        self._clock = clock
        self._new_write_id = new_write_id

    async def get(self, instance_ref: str) -> OperationResult[InstanceRecord]:
        """One record."""
        return await self._instances.record_by_ref(instance_ref)

    async def list_instances(self, page_size: int | None = None, page_token: str | None = None) -> OperationResult[InstancePage]:
        """One page of the whole table read under [webhooks] max_instances, sorted by ``instance_ref``."""
        size = self._settings.admin_page_size_default if page_size is None else page_size
        if not 1 <= size <= self._settings.admin_page_size_max:
            return _invalid(f"page_size is between 1 and {self._settings.admin_page_size_max}")
        after = None if page_token is None else decode_page_token(page_token)
        if page_token is not None and after is None:
            return _invalid("page_token is not one this listing issued")
        read = await self._instances.all_records(self._settings.max_instances)
        if read.data is None:
            return _relay(read)
        remaining = [
            record for record in sorted(read.data, key=lambda r: r.instance_ref) if after is None or record.instance_ref > after
        ]
        page = tuple(remaining[:size])
        token = encode_page_token(page[-1].instance_ref) if len(remaining) > size else None
        return OperationResult.success(data=InstancePage(records=page, next_page_token=token))

    async def observations(self, instance_ref: str) -> OperationResult[InstanceObservations]:
        """What the legacy route observed."""
        return await self._instances.observations(instance_ref)

    async def deliveries(self, instance_ref: str, limit: int | None = None) -> OperationResult[tuple[DeliveryView, ...]]:
        """The instance's last deliveries under [webhooks] admin_deliveries_default and admin_deliveries_max."""
        size = self._settings.admin_deliveries_default if limit is None else limit
        if not 1 <= size <= self._settings.admin_deliveries_max:
            return _invalid(f"limit is between 1 and {self._settings.admin_deliveries_max}")
        found = await self._instances.record_by_ref(instance_ref)
        if found.data is None:
            return _relay(found)
        items = await self._inbox.by_instance(instance_ref, size)
        if items.data is None:
            return _relay(items)
        return OperationResult.success(data=tuple(delivery_view(item) for item in items.data))

    async def update(
        self,
        caller: AuditCaller,
        instance_ref: str,
        patch: InstancePatch,
        *,
        if_match: RevisionMatch | None,
        reason: str | None = None,
    ) -> OperationResult[InstanceRecord]:
        """Write the masked fields; refused without ``if_match``."""
        if if_match is None:
            message = "an update names the revision it read"
            return await self._refuse(caller, UPDATE_ACTION, instance_ref, None, ErrorCode.PRECONDITION_REQUIRED, message)

        def plan(record: InstanceRecord) -> _Plan:
            rules = PatchRules(
                kinds=self._catalogue.items(sender_kinds_content_kind()),
                tenants=self._systems.tenants(),
                max_kinds=self._settings.max_kinds_per_instance,
                max_text_chars=self._settings.admin_text_max_chars,
            )
            problem = patch_problem(record, patch, rules)
            return _Refusal(ErrorCode.INVALID_REQUEST, problem) if problem else (patched(record, patch), patch.fields)

        return await self._write(caller, UPDATE_ACTION, instance_ref, if_match, reason, plan)

    async def disable(
        self, caller: AuditCaller, instance_ref: str, *, if_match: RevisionMatch | None = None, reason: str | None = None
    ) -> OperationResult[InstanceRecord]:
        """Write ``state`` disabled."""
        return await self._set_state(caller, DISABLE_ACTION, instance_ref, InstanceState.DISABLED, if_match, reason)

    async def enable(
        self, caller: AuditCaller, instance_ref: str, *, if_match: RevisionMatch | None = None, reason: str | None = None
    ) -> OperationResult[InstanceRecord]:
        """Write ``state`` active."""
        return await self._set_state(caller, ENABLE_ACTION, instance_ref, InstanceState.ACTIVE, if_match, reason)

    async def replay(
        self, caller: AuditCaller, instance_ref: str, item_id: str, *, reason: str | None = None
    ) -> OperationResult[DeliveryView]:
        """Make a dead or render_failed item due now; its key is built from ``instance_ref``."""
        found = await self._instances.record_by_ref(instance_ref)
        if found.data is None:
            return await self._missing(caller, REPLAY_ACTION, instance_ref, found)
        delivery_id = delivery_id_of(item_id)
        for _ in range(self._settings.admin_write_attempts):
            current = await self._inbox.get(item_key(instance_ref, delivery_id)) if delivery_id else None
            if current is None or current.status is OperationStatus.NOT_FOUND:
                return await self._refuse(
                    caller, REPLAY_ACTION, instance_ref, None, ErrorCode.NOT_FOUND, "no such delivery", OperationStatus.NOT_FOUND
                )
            if current.data is None:
                return _relay(current)
            item = current.data
            if item.state not in REPLAYABLE_STATES:
                message = "only a dead or render_failed delivery is replayed"
                return await self._refuse(caller, REPLAY_ACTION, instance_ref, None, ErrorCode.INVALID_STATE, message)
            new = replayed(item, now=self._clock(), ttl_seconds=self._settings.inbox_ttl_seconds)
            written = await self._inbox.replace(item, new)
            if not written.is_success:
                return _relay(written)
            if written.data is not None:
                await self._record(caller, REPLAY_ACTION, instance_ref, None, None, reason)
                logger.info("webhook_delivery_replayed", instance_ref=instance_ref)
                return OperationResult.success(data=delivery_view(new))
        return await self._refuse(caller, REPLAY_ACTION, instance_ref, None, ErrorCode.WRITE_CONFLICT, _ITEM_CHANGED)

    async def _set_state(
        self,
        caller: AuditCaller,
        action: str,
        instance_ref: str,
        state: InstanceState,
        if_match: RevisionMatch | None,
        reason: str | None,
    ) -> OperationResult[InstanceRecord]:
        def plan(record: InstanceRecord) -> _Plan:
            return None if record.state is state else (replace(record, state=state), frozenset({InstanceField.STATE}))

        return await self._write(caller, action, instance_ref, if_match, reason, plan)

    async def _write(
        self,
        caller: AuditCaller,
        action: str,
        instance_ref: str,
        if_match: RevisionMatch | None,
        reason: str | None,
        plan: Callable[[InstanceRecord], _Plan],
    ) -> OperationResult[InstanceRecord]:
        conditional = if_match is not None and if_match.names_revision
        attempts = 1 if conditional else self._settings.admin_write_attempts
        revision_read: int | None = None
        for _ in range(attempts):
            read = await self._instances.record_by_ref(instance_ref)
            if read.data is None:
                return await self._missing(caller, action, instance_ref, read)
            record = read.data
            revision_read = record.revision
            if record.unreadable:
                message = f"the record holds values this release cannot read: {', '.join(sorted(record.unreadable))}"
                return await self._refuse(caller, action, instance_ref, record.revision, ErrorCode.INVALID_STATE, message)
            if if_match is not None and not if_match.matches(record.revision):
                return await self._refuse(caller, action, instance_ref, record.revision, ErrorCode.PRECONDITION_FAILED, _CHANGED)
            planned = plan(record)
            if isinstance(planned, _Refusal):
                return await self._refuse(caller, action, instance_ref, record.revision, planned.code, planned.message)
            if planned is None:
                return OperationResult.success(data=record)
            new, fields = planned
            written = await self._instances.update_guarded(new, fields, revision=record.revision, write_id=self._new_write_id())
            if not written.is_success:
                return written
            if written.data is not None:
                await self._record(caller, action, instance_ref, written.data.revision, None, reason)
                logger.info("webhook_instance_written", action=action, instance_ref=instance_ref, revision=written.data.revision)
                return OperationResult.success(data=written.data)
        if conditional:
            return await self._refuse(caller, action, instance_ref, revision_read, ErrorCode.PRECONDITION_FAILED, _CHANGED)
        return await self._refuse(caller, action, instance_ref, revision_read, ErrorCode.WRITE_CONFLICT, _CONFLICT)

    async def _missing[T](
        self, caller: AuditCaller, action: str, instance_ref: str, result: OperationResult[Any]
    ) -> OperationResult[T]:
        if result.status is not OperationStatus.NOT_FOUND:
            return _relay(result)
        return await self._refuse(
            caller, action, instance_ref, None, ErrorCode.NOT_FOUND, "no such instance", OperationStatus.NOT_FOUND
        )

    async def _refuse[T](
        self,
        caller: AuditCaller,
        action: str,
        instance_ref: str,
        revision: int | None,
        code: ErrorCode,
        message: str,
        status: OperationStatus = OperationStatus.PERMANENT_ERROR,
    ) -> OperationResult[T]:
        await self._record(caller, action, instance_ref, revision, code, message)
        logger.info("webhook_admin_refused", action=action, instance_ref=instance_ref, error_code=code.value)
        return OperationResult.error(status, message, code)

    async def _record(
        self,
        caller: AuditCaller,
        action: str,
        instance_ref: str,
        revision: int | None,
        code: ErrorCode | None,
        reason: str | None,
    ) -> None:
        await self._audit.record(
            AuditEvent(
                actor=caller.actor,
                action=action,
                target=AuditTarget(kind=_INSTANCE_TARGET, id=instance_ref, revision=revision),
                outcome=AuditOutcome.APPLIED if code is None else AuditOutcome.REFUSED,
                surface=caller.surface,
                occurred_at=self._clock(),
                error_code=code,
                reason=reason,
                source_address=caller.source_address,
            )
        )


@lru_cache(maxsize=1)
def observation_slots(size: int) -> threading.BoundedSemaphore:
    """The process's bulkhead for delivery observations, one per configured size.

    An observation runs after the answer, in the threadpool the legacy route's own requests use;
    the bulkhead keeps a slow store from taking more than ``size`` of its workers (decisions/reliability.md).
    """
    return threading.BoundedSemaphore(size)


class DeliveryObserver:
    """Records what one delivery showed on its instance record: one read and, when something is new, one guarded update.

    A transitional writer outside ``WebhookAdmin`` (decisions/managed-content.md). The record is read and
    written by its URL key, which is never logged; log lines carry ``instance_ref``. A missing record is
    never created and a lost guard writes nothing: a later delivery records the fact.
    TODO(TASK-37.5): delete with the legacy route.
    """

    def __init__(self, records: RecordStore, table: RecordTable, *, max_topics: int, clock: Callable[[], datetime]) -> None:
        self._records = records
        self._table = table
        self._max_topics = max_topics
        self._clock = clock

    def observe(self, url_id: str, seen: DeliverySeen) -> None:
        """Record what ``seen`` adds to the record keyed ``url_id``; a store failure is logged, never raised."""
        read = self._records.get(self._table, {"id": url_id})
        if read.status is OperationStatus.NOT_FOUND:
            logger.debug("webhook_observation_skipped", reason="not_found")
            return
        if not read.is_success or not isinstance(read.data, dict):
            _observation_failed(None, read)
            return
        item = read.data
        instance_ref = item.get(INSTANCE_REF) if isinstance(item.get(INSTANCE_REF), str) else None
        plan = plan_observation(item, seen, now=self._clock(), max_topics=self._max_topics)
        if plan is None:
            return
        written = self._records.update(self._table, {"id": url_id}, plan.changes, expected=plan.expected)
        if written.is_success and written.data is not None:
            logger.info("webhook_delivery_observed", instance_ref=instance_ref, fact=plan.new_fact, topic_added=plan.topic_added)
        elif written.is_success or written.status is OperationStatus.NOT_FOUND:
            logger.debug("webhook_observation_skipped", reason="guard_lost", instance_ref=instance_ref)
        else:
            _observation_failed(instance_ref, written)


def observe_delivery(
    services: ServiceResolver, url_id: str, shape: DeliveryShape, content_type: str | None, topic_arn: str | None
) -> None:
    """Record on the instance keyed ``url_id`` what a delivery the legacy route answered showed; never raises.

    ``content_type`` is mapped onto an allowlist and ``topic_arn`` is kept only for SNS and when it is a
    well-formed ARN; the caller passes it only once the message's signature verified. With every
    observation slot busy the delivery is skipped. Any failure is one WARNING, since the delivery was
    already answered (decisions/reliability.md, best-effort work after an answer).
    TODO(TASK-37.5): delete with the legacy route.
    """
    settings = get_webhooks_settings()
    slots = observation_slots(settings.observation_max_in_flight)
    if not slots.acquire(blocking=False):
        logger.debug("webhook_observation_skipped", reason="busy")
        return
    try:
        topic = checked_topic_arn(topic_arn, settings.observation_max_topic_arn_chars) if shape is DeliveryShape.AWS_SNS else None
        DeliveryObserver(
            services.get(RecordStore),
            instances_table(settings.instances_table_name),
            max_topics=settings.observation_max_topic_arns,
            clock=lambda: datetime.now(UTC),
        ).observe(url_id, DeliverySeen(shape, media_class(content_type), topic))
    except Exception as error:  # noqa: BLE001 -- the delivery was answered; a failed observation is logged once
        logger.warning("webhook_observation_failed", instance_ref=None, error_type=type(error).__name__)
    finally:
        slots.release()


class SnsSubscriptionChange(StrEnum):
    """A change SNS reports to a webhook: a subscription confirmed by the bot, or ended."""

    CONFIRMED = "confirmed"
    UNSUBSCRIBED = "unsubscribed"


SNS_ACTOR_ISSUER = "aws-sns"
_SNS_SUBSCRIPTION_ACTIONS = {
    SnsSubscriptionChange.CONFIRMED: "webhooks.subscription.confirm",
    SnsSubscriptionChange.UNSUBSCRIBED: "webhooks.subscription.delete",
}
_UNREFERENCED = "unreferenced"


_SNS_SUBSCRIPTION_TYPES = frozenset({"SubscriptionConfirmation", "UnsubscribeConfirmation"})
_security_audit = structlog.get_logger("security_audit")


@dataclass(frozen=True, slots=True)
class SnsSenderCheck:
    """What the sender-account floor says of one verified SNS message.

    ``first_report`` is true when the unlisted (instance, account) pair is not among the pairs this
    process remembers, so operators are told once per remembered pair, not on every message. The memory
    holds ``[webhooks] sns_unlisted_sender_memory`` pairs; past it the least recently seen pair is
    forgotten and reported again when it next sends, which bounds memory and only repeats a report.
    """

    verdict: SenderVerdict
    account: str | None
    first_report: bool


class _ReportedSenders:
    """The (instance, account) pairs already reported, oldest forgotten first past the bound."""

    def __init__(self) -> None:
        self._pairs: OrderedDict[tuple[str, str | None], None] = OrderedDict()
        self._lock = threading.Lock()

    def first(self, pair: tuple[str, str | None], bound: int) -> bool:
        with self._lock:
            if pair in self._pairs:
                self._pairs.move_to_end(pair)
                return False
            self._pairs[pair] = None
            while len(self._pairs) > bound:
                self._pairs.popitem(last=False)
            return True

    def clear(self) -> None:
        with self._lock:
            self._pairs.clear()


_reported_senders = _ReportedSenders()


class SenderSnapshots:
    """Holds this replica's last good read of the organisation's sender accounts; only the refresh job writes it."""

    def __init__(self) -> None:
        self._latest: SenderSnapshot | None = None

    @property
    def latest(self) -> SenderSnapshot | None:
        """The last snapshot kept, whatever its age."""
        return self._latest

    def keep(self, snapshot: SenderSnapshot) -> None:
        """Replace the snapshot whole, so a reader on another thread sees the old one or the new one."""
        self._latest = snapshot

    def drop(self) -> None:
        """Forget the snapshot."""
        self._latest = None


SENDER_SNAPSHOTS = SenderSnapshots()


class SenderAccounts:
    """Read-only view of the SNS sender floor's effective list, read at each use.

    The list changes while the process runs, so a caller keeps the view and calls ``current()`` for
    each message, never keeping the policy it returns (decisions/dependency-injection.md).
    """

    def __init__(
        self, settings: WebhooksSettings, snapshots: SenderSnapshots, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._configured = settings.sns_sender_policy()
        self._max_age = settings.sns_sender_groups_max_age
        self._snapshots = snapshots
        self._clock = clock

    def current(self) -> SnsSenderPolicy:
        """The configured accounts, plus the organisation snapshot's while it is within its maximum age."""
        snapshot = self._snapshots.latest
        if snapshot is None or not snapshot.fresh(self._clock(), self._max_age):
            return self._configured
        return self._configured.including(snapshot.accounts)


def sns_sender_accounts() -> SenderAccounts:
    """The view over the [webhooks] slice and this process's snapshot."""
    return SenderAccounts(get_webhooks_settings(), SENDER_SNAPSHOTS)


def check_sns_sender(message_type: str, topic_arn: object, instance_ref: str | None) -> SnsSenderCheck:
    """Apply the sender-account floor to one SNS message whose signature verified (decisions/security.md Webhooks).

    A subscription or unsubscribe confirmation passes only from a listed account, in either mode; a
    notification from an unlisted account is reported in report_only and refused in enforce. Each
    unlisted sender is one ``webhook_sns_sender_unlisted`` WARNING on the ``security_audit`` logger,
    naming the account and the instance reference, never the topic, the URL token or the SubscribeURL.
    TODO(TASK-37.5): deleted with the legacy route, its only caller; the pipeline calls report_sns_sender.
    """
    settings = get_webhooks_settings()
    verdict, account = report_sns_sender(sns_sender_accounts().current(), message_type, topic_arn, instance_ref)
    if verdict is SenderVerdict.LISTED:
        return SnsSenderCheck(verdict, account, first_report=False)
    reference = instance_ref or _UNREFERENCED
    first = _reported_senders.first((reference, account), settings.sns_unlisted_sender_memory)
    return SnsSenderCheck(verdict, account, first_report=first)


def report_sns_sender(
    policy: SnsSenderPolicy, message_type: str, topic_arn: object, instance_ref: str | None
) -> tuple[SenderVerdict, str | None]:
    """Apply ``policy`` to one verified SNS message and log an unlisted sender; return the verdict and the account.

    A subscription or unsubscribe confirmation passes only from a listed account; a notification
    follows the policy's mode. Every SNS entry point logs the same ``webhook_sns_sender_unlisted``
    WARNING on the ``security_audit`` logger, with the verdict, message class, account, instance
    reference and mode, never the topic, the URL token or the SubscribeURL.
    """
    subscription = message_type in _SNS_SUBSCRIPTION_TYPES
    verdict = policy.subscription(topic_arn) if subscription else policy.notification(topic_arn)
    account = policy.account(topic_arn)
    if verdict is not SenderVerdict.LISTED:
        _security_audit.warning(
            "webhook_sns_sender_unlisted",
            verdict=verdict.value,
            message_class="subscription" if subscription else "notification",
            account=account,
            instance_ref=instance_ref or _UNREFERENCED,
            mode=policy.mode.value,
        )
    return verdict, account


def sns_sender_listed(topic_arn: object) -> bool:
    """True when the topic's account is on the sender floor; logs nothing, for a handler re-checking its sender."""
    return sns_sender_accounts().current().subscription(topic_arn) is SenderVerdict.LISTED


def forget_reported_sns_senders() -> None:
    """Forget every reported (instance, account) pair; tests start from an empty memory."""
    _reported_senders.clear()


def sns_confirmation_url_allowed(url: object) -> bool:
    """True when a SubscribeURL may be fetched: https on an SNS regional host, nothing ambiguous."""
    return isinstance(url, str) and is_sns_host_url(url)


def sns_fetch_timeout_seconds() -> float:
    """Timeout of one SubscribeURL fetch, from the [webhooks] settings."""
    return get_webhooks_settings().sns_fetch_timeout_seconds


def sns_subscription_event(
    change: SnsSubscriptionChange, topic_arn: str, instance_ref: str | None, occurred_at: datetime
) -> AuditEvent:
    """The audit record of an SNS subscription change: the topic, a machine SNS vouched for, acting on the instance.

    The instance is named by its ``instance_ref``, never by the URL token; one without a reference
    is named ``unreferenced`` (decisions/observability.md, Audit records).
    """
    return AuditEvent(
        actor=ActorReference(kind=ActorKind.MACHINE, issuer=SNS_ACTOR_ISSUER, subject=topic_arn),
        action=_SNS_SUBSCRIPTION_ACTIONS[change],
        target=AuditTarget(kind="webhook_instance", id=instance_ref or _UNREFERENCED),
        outcome=AuditOutcome.APPLIED,
        surface=AuditSurface.WEBHOOK,
        occurred_at=occurred_at,
    )


async def record_sns_subscription(
    services: ServiceResolver, change: SnsSubscriptionChange, topic_arn: str, instance_ref: str | None
) -> None:
    """Record one SNS subscription change on the audit trail after the route answered; never raises.

    The trail logs and stores the record, and logs a failed store at ERROR itself; anything else is
    one ERROR here, since the change already happened.
    TODO(TASK-37.5): the pipeline records its own confirmations once the legacy route is deleted.
    """
    try:
        trail = build_audit_trail(services)
        await trail.record(sns_subscription_event(change, topic_arn, instance_ref, datetime.now(UTC)))
    except Exception as error:  # noqa: BLE001 -- the subscription changed; a failed record is logged, never raised
        logger.error("webhook_sns_subscription_audit_failed", instance_ref=instance_ref, error_type=type(error).__name__)


def record_legacy_admin_change(
    scopes: ServiceScopeOpener,
    body: Mapping[str, Any],
    action: str,
    instance_ref: str | None,
    revision: int | None,
    *,
    error_code: ErrorCode | None = None,
) -> None:
    """Record one legacy Slack admin write by the user of the interaction ``body``; never raises.

    Runs in the sync Bolt handler's thread: one service scope, one event loop. The trail logs and
    stores the record, and logs a failed store at ERROR itself; anything else is one ERROR here,
    since the write already happened. A record without a reference is named ``unreferenced``.
    """
    try:
        target = instance_ref or LEGACY_UNREFERENCED
        caller = slack_audit_caller(body)
        event = legacy_admin_event(caller, action, target, revision, datetime.now(UTC), error_code=error_code)
        with scopes.create_scope() as services:
            asyncio.run(build_audit_trail(services).record(event))
    except Exception as error:  # noqa: BLE001 -- the webhook changed; a failed record is logged, never raised
        logger.error(
            "webhook_legacy_admin_audit_failed", action=action, instance_ref=instance_ref, error_type=type(error).__name__
        )


def _observation_failed(instance_ref: str | None, result: OperationResult[Any]) -> None:
    logger.warning(
        "webhook_observation_failed", instance_ref=instance_ref, status=result.status.value, error_code=result.error_code
    )
