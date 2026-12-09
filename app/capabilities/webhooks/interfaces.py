"""The ports the webhooks services depend on; adapters and stores implement them.

A destination's ``system`` picks the poster (decisions/webhooks.md 1: one adapter per
platform). The stores speak the domain model, never raw attribute shapes; the SNS port
fetches certificates and confirms subscriptions. Nothing here names a platform's types.
Every port is async: its adapter offloads any blocking call (decisions/outbound-clients.md).
"""

from datetime import datetime
from typing import Protocol

from capabilities.audit.api import AuditCaller
from capabilities.webhooks.domain.admin import (
    DeliveryView,
    InstanceField,
    InstanceObservations,
    InstancePage,
    InstancePatch,
    InstanceRecord,
    RevisionMatch,
)
from capabilities.webhooks.domain.inbox import InboxItem
from capabilities.webhooks.domain.kinds import Destination, WebhookInstance
from capabilities.webhooks.domain.messages import OutboundMessage
from contracts.operations import OperationResult


class DeliveryPoster(Protocol):
    """Posts one delivery's messages; holds what is cached for that delivery only (mention lookups)."""

    async def post(self, destination: Destination, message: OutboundMessage) -> OperationResult[str]:
        """Post ``message`` to ``destination``; success carries the platform's message id.

        A transient failure carries the platform's ``retry_after``: the inbox retries the
        item, so the poster never waits or retries in process.
        """
        ...


class ChannelPoster(Protocol):
    """One platform's poster."""

    def for_delivery(self) -> DeliveryPoster:
        """Open a poster for one delivery, shared by its destinations on this platform."""
        ...


class WebhookStore(Protocol):
    """Reads instances; the control plane is their one writer."""

    async def by_url_id(self, webhook_id: str) -> OperationResult[WebhookInstance]:
        """The provisioned instance behind a URL token; NOT_FOUND when there is none.

        The token is used for this lookup only and never appears in the result.
        """
        ...

    async def by_ref(self, instance_ref: str) -> OperationResult[WebhookInstance]:
        """The provisioned instance with ``instance_ref``; NOT_FOUND when there is none."""
        ...


class InstanceRecords(Protocol):
    """The control plane's reads and guarded writes of instances, by ``instance_ref`` only."""

    async def record_by_ref(self, instance_ref: str) -> OperationResult[InstanceRecord]:
        """The record of ``instance_ref``, read strongly consistent; NOT_FOUND when there is none."""
        ...

    async def all_records(self, max_items: int) -> OperationResult[tuple[InstanceRecord, ...]]:
        """Every record, in no order; READ_LIMIT_EXCEEDED past ``max_items``, never a truncated list."""
        ...

    async def observations(self, instance_ref: str) -> OperationResult[InstanceObservations]:
        """What the legacy route observed on ``instance_ref``; NOT_FOUND when there is no such instance."""
        ...

    async def update_guarded(
        self, record: InstanceRecord, fields: frozenset[InstanceField], *, revision: int, write_id: str
    ) -> OperationResult[InstanceRecord]:
        """Write ``fields`` of ``record`` with revision ``revision + 1`` and ``write_id``, guarded on ``revision``.

        Success carries the stored record; success with no data means another writer changed the
        record first. A guard the SDK's retry reports unmet counts as applied when the record carries
        ``write_id``.
        """
        ...


class InboxStore(Protocol):
    """The durable inbox. Writes are conditional: an insert only where no item has the key,
    and every change only while the item still has the state and owner the writer read."""

    async def insert(self, item: InboxItem) -> OperationResult[bool]:
        """Insert ``item``; True when it is new, False when its key already exists."""
        ...

    async def get(self, key: str) -> OperationResult[InboxItem]:
        """Read one item, strongly consistent; NOT_FOUND when there is none."""
        ...

    async def replace(self, current: InboxItem, new: InboxItem) -> OperationResult[InboxItem]:
        """Write ``new``'s changes over ``current``, guarded on ``current``'s state and owner.

        Success carries ``new``; success with no data means the guard was lost (another worker
        owns the item) and nothing was written.
        """
        ...

    async def due(self, now: datetime, limit: int) -> OperationResult[tuple[InboxItem, ...]]:
        """Up to ``limit`` items whose lease or retry is due, oldest first (may lag writes)."""
        ...

    async def by_instance(self, instance_ref: str, limit: int) -> OperationResult[tuple[InboxItem, ...]]:
        """The last ``limit`` items of ``instance_ref``, newest first (may lag writes)."""
        ...


class SnsCertificates(Protocol):
    """Fetches SNS signing certificates, from an SNS host only."""

    async def certificate(self, url: str) -> OperationResult[bytes]:
        """The PEM certificate at ``url``; a transient failure means verification could not run."""
        ...


class SubscriptionConfirmer(Protocol):
    """Confirms an SNS subscription from its inbox item."""

    async def confirm(self, subscribe_url: str) -> OperationResult[None]:
        """Visit ``subscribe_url`` once, with no redirects."""
        ...


class WebhookAdmin(Protocol):
    """The control plane: the one writer of instances, its reads, and delivery replay (decisions/webhooks.md 5b).

    Writes take the ``AuditCaller`` first and record one audit event per applied write and per
    refusal; a disable or enable that finds the instance already in that state writes nothing.
    An update requires ``if_match``, the revisions the caller's If-Match names; disable and enable check
    it when given. A write that names a revision is refused when the revision moved, a lost guard
    included; one that names none (no ``if_match``, ``*``, a replay) reads and plans again on a lost
    guard, up to ``[webhooks] admin_write_attempts``, then answers WRITE_CONFLICT. A store failure is
    returned as it is and changes nothing.
    """

    async def get(self, instance_ref: str) -> OperationResult[InstanceRecord]:
        """One record; NOT_FOUND when there is none."""
        ...

    async def list_instances(self, page_size: int | None = None, page_token: str | None = None) -> OperationResult[InstancePage]:
        """One page of records in ``instance_ref`` order; INVALID_REQUEST for a size or token out of bounds."""
        ...

    async def observations(self, instance_ref: str) -> OperationResult[InstanceObservations]:
        """What the legacy route observed on the instance."""
        ...

    async def deliveries(self, instance_ref: str, limit: int | None = None) -> OperationResult[tuple[DeliveryView, ...]]:
        """The instance's last deliveries, newest first, never a payload."""
        ...

    async def update(
        self,
        caller: AuditCaller,
        instance_ref: str,
        patch: InstancePatch,
        *,
        if_match: RevisionMatch | None,
        reason: str | None = None,
    ) -> OperationResult[InstanceRecord]:
        """Write the masked fields of ``patch``; the result must still be a valid, owned instance."""
        ...

    async def disable(
        self, caller: AuditCaller, instance_ref: str, *, if_match: RevisionMatch | None = None, reason: str | None = None
    ) -> OperationResult[InstanceRecord]:
        """Write ``state`` disabled: the instance answers 404 and its items dead-letter."""
        ...

    async def enable(
        self, caller: AuditCaller, instance_ref: str, *, if_match: RevisionMatch | None = None, reason: str | None = None
    ) -> OperationResult[InstanceRecord]:
        """Write ``state`` active."""
        ...

    async def replay(
        self, caller: AuditCaller, instance_ref: str, item_id: str, *, reason: str | None = None
    ) -> OperationResult[DeliveryView]:
        """Make a dead or render_failed item of the instance due now, attempts reset and progress kept."""
        ...
