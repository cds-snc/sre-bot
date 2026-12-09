"""The webhooks stores on the records contract: instances and the durable inbox.

Both are async ports over the sync ``RecordStore``; each call runs its record work in one
``asyncio.to_thread`` inside the adapter, never in its callers (decisions/outbound-clients.md
async ports). Stored items are untrusted on read (decisions/managed-content.md): an instance
missing a required attribute is unreadable and logged, never guessed (cloud-portability.md
persisted enum values). No raw attribute shape leaves this module (decisions/webhooks.md Checks).

Admin writes set the masked fields, the next ``revision`` and the call's ``last_write_id`` in one
update guarded on the revision read; a guard reported unmet is settled by one strongly consistent read,
which shows this call's write id when the SDK retried it (decisions/webhooks.md 5b).

The inbox item's own conditional insert is the delivery dedupe, and every later write is a
guarded update on the state and owner the writer read. A guarded update the SDK retried after
a lost response reports its guard unmet; the store settles it with one strongly consistent
read before reporting the guard lost (decisions/outbound-clients.md, unconfirmed writes).
"""

import asyncio
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import structlog

from capabilities.webhooks.domain.admin import InstanceField, InstanceObservations, InstanceRecord
from capabilities.webhooks.domain.inbox import DUE_STATES, DeliveryOutcome, InboxItem, ItemKind, ItemState
from capabilities.webhooks.domain.kinds import (
    PROTOCOLS,
    REVISION_ATTRIBUTE,
    STATE_ATTRIBUTE,
    AuthTier,
    Destination,
    InstanceState,
    Owner,
    TeamConversation,
    WebhookInstance,
)
from capabilities.webhooks.domain.observation import TOPIC_ARNS as OBSERVED_TOPIC_ARNS
from capabilities.webhooks.domain.observation import TOPIC_REVISION as OBSERVED_TOPIC_REVISION
from capabilities.webhooks.interfaces import InboxStore, InstanceRecords, WebhookStore
from contracts.operations import OperationResult, OperationStatus
from contracts.records import (
    READ_LIMIT_EXCEEDED,
    KeySchema,
    RecordChange,
    RecordIndex,
    RecordQuery,
    RecordStore,
    RecordTable,
    RemoveAttribute,
    SetAttribute,
    SortCondition,
    SortOperator,
    SortOrder,
)
from contracts.workplace import WorkplaceSystem

logger = structlog.get_logger()

# Attribute names; the indexes match terraform/dynamodb.tf.
INSTANCE_REF = "instance_ref"
DUE_BUCKET = "due"
DUE_BUCKET_VALUE = "due"
DUE_AT = "due_at"
RECEIVED_AT = "received_at"
LAST_WRITE_ID = "last_write_id"
_URL_KEY = "id"
_OBSERVED_PREFIX = "observed_"
_INBOX_KEY = "item_key"
_MUTABLE = ("state", "owner", DUE_BUCKET, DUE_AT, "attempts", "done_targets", "last_error", "expires_at")
_UNREADABLE = "a stored webhook item could not be read"


def instances_table(name: str) -> RecordTable:
    """The instances table: keyed by the URL token, with a sparse index on ``instance_ref``."""
    return RecordTable(
        name=name,
        key=KeySchema(partition="id"),
        indexes={"by_instance_ref": RecordIndex(physical_name="by_instance_ref", key=KeySchema(partition=INSTANCE_REF))},
    )


def inbox_table(name: str) -> RecordTable:
    """The inbox table: sparse indexes for due items (the sweeper) and per-instance history."""
    return RecordTable(
        name=name,
        key=KeySchema(partition=_INBOX_KEY),
        indexes={
            "by_due": RecordIndex(physical_name="by_due", key=KeySchema(partition=DUE_BUCKET, sort=DUE_AT)),
            "by_instance": RecordIndex(physical_name="by_instance", key=KeySchema(partition=INSTANCE_REF, sort=RECEIVED_AT)),
        },
    )


def _number(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise ValueError("not a number")
    return int(value)


def _strings(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list | tuple) or not all(isinstance(entry, str) for entry in value):
        raise ValueError("not a list of strings")
    return tuple(value)


def _text(item: Mapping[str, Any], name: str) -> str:
    value = item.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} is missing")
    return value


def _destination(raw: object) -> Destination | None:
    if not isinstance(raw, Mapping):
        return None
    try:
        return Destination(
            system=WorkplaceSystem(_text(raw, "system")),
            tenant=str(raw.get("tenant", "")),
            conversation_id=str(raw.get("conversation_id", "")),
            triage=raw.get("triage") is True,
        )
    except ValueError:
        return None


def _owner(raw: object) -> Owner | None:
    if raw is None:
        return None
    if not isinstance(raw, Mapping) or not isinstance(raw.get("contact"), Mapping):
        raise ValueError("owner is not a map with a contact map")
    contact = raw["contact"]
    return Owner(
        team=_text(raw, "team"),
        contact=TeamConversation(
            system=WorkplaceSystem(_text(contact, "system")),
            tenant=_text(contact, "tenant"),
            conversation_id=_text(contact, "conversation_id"),
        ),
    )


def _owner_attribute(owner: Owner) -> dict[str, Any]:
    contact = owner.contact
    return {
        "team": owner.team,
        "contact": {"system": contact.system.value, "tenant": contact.tenant, "conversation_id": contact.conversation_id},
    }


def _revision(value: object) -> int:
    """The stored revision; absent reads as 0.

    Raises:
        ValueError: The stored value is not a whole number of at least 0.
    """
    if value is None:
        return 0
    revision = _number(value)
    if revision < 0 or revision != value:
        raise ValueError("revision is not a whole number")
    return revision


def _record_state(item: Mapping[str, Any]) -> InstanceState:
    stored = item.get(STATE_ATTRIBUTE)
    if stored is not None:
        return InstanceState(stored)
    active = item.get("active")
    if not isinstance(active, bool):
        raise ValueError("active is not a boolean")
    return InstanceState.ACTIVE if active else InstanceState.DISABLED


def record_from_item(item: Mapping[str, Any]) -> InstanceRecord | None:
    """The admin's record of a stored item; None for an item without an ``instance_ref``.

    A malformed optional attribute is dropped and the drop logged once; a state, auth tier, protocol
    or revision that cannot be read is named in ``unreadable``, never defaulted.
    """
    ref = item.get(INSTANCE_REF)
    if not isinstance(ref, str) or not ref:
        return None
    unreadable: set[str] = set()
    dropped: list[str] = []

    def read[T](name: str, reader: Callable[[], T], fallback: T, *, required: bool) -> T:
        try:
            return reader()
        except ValueError, TypeError:
            if required:
                unreadable.add(name)
            else:
                dropped.append(name)
            return fallback

    raw_protocol = item.get("protocol")
    protocol = raw_protocol if isinstance(raw_protocol, str) and raw_protocol in PROTOCOLS else None
    if raw_protocol is not None and protocol is None:
        unreadable.add("protocol")
    name = item.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        dropped.append("name")
    raw_destinations = item.get("destinations")
    stored_destinations = raw_destinations if isinstance(raw_destinations, list) else []
    destinations = tuple(found for raw in stored_destinations if (found := _destination(raw)) is not None)
    if (raw_destinations is not None and not isinstance(raw_destinations, list)) or len(destinations) != len(stored_destinations):
        dropped.append("destinations")
    record = InstanceRecord(
        instance_ref=ref,
        revision=read(REVISION_ATTRIBUTE, lambda: _revision(item.get(REVISION_ATTRIBUTE)), 0, required=True),
        name=name if isinstance(name, str) and name.strip() else None,
        owner=read("owner", lambda: _owner(item.get("owner")), None, required=False),
        auth_tier=read("auth_tier", lambda: AuthTier(_text(item, "auth_tier")), None, required=True),
        protocol=protocol,
        sender_kinds=read("sender_kinds", lambda: _strings(item.get("sender_kinds")), (), required=False),
        destinations=destinations,
        state=read(STATE_ATTRIBUTE, lambda: _record_state(item), None, required=True),
        topic_arns=read("topic_arns", lambda: _strings(item.get("topic_arns")), (), required=False),
        unreadable=frozenset(unreadable),
    )
    if dropped:
        logger.warning("webhook_instance_attributes_dropped", instance_ref=ref, attributes=sorted(dropped))
    if unreadable:
        logger.warning("webhook_instance_unreadable", instance_ref=ref, attributes=sorted(unreadable))
    return record


def _observations(item: Mapping[str, Any]) -> InstanceObservations:
    facts = {
        name.removeprefix(_OBSERVED_PREFIX): value
        for name, value in item.items()
        if name.startswith(_OBSERVED_PREFIX)
        and name not in (OBSERVED_TOPIC_ARNS, OBSERVED_TOPIC_REVISION)
        and isinstance(value, str)
    }
    try:
        topics = _strings(item.get(OBSERVED_TOPIC_ARNS))
    except ValueError:
        topics = ()
    return InstanceObservations(facts=facts, topic_arns=topics)


def _field_change(record: InstanceRecord, name: InstanceField) -> RecordChange:
    match name:
        case InstanceField.OWNER:
            return SetAttribute("owner", _owner_attribute(record.owner)) if record.owner else RemoveAttribute("owner")
        case InstanceField.NAME:
            return SetAttribute("name", record.name) if record.name else RemoveAttribute("name")
        case InstanceField.PROTOCOL:
            return SetAttribute("protocol", record.protocol) if record.protocol else RemoveAttribute("protocol")
        case InstanceField.SENDER_KINDS:
            return SetAttribute("sender_kinds", list(record.sender_kinds))
        case InstanceField.TOPIC_ARNS:
            return SetAttribute("topic_arns", list(record.topic_arns)) if record.topic_arns else RemoveAttribute("topic_arns")
        case InstanceField.STATE:
            if record.state is None:
                raise ValueError("a state write needs a state")
            return SetAttribute(STATE_ATTRIBUTE, record.state.value)


def instance_from_item(item: Mapping[str, Any]) -> WebhookInstance | None:
    """The instance a stored item describes; None for a legacy-only item (not provisioned).

    Raises:
        ValueError: A provisioned item misses a required attribute or holds an unknown value.
    """
    if not item.get(INSTANCE_REF) or not item.get("protocol"):
        return None
    destinations = []
    for raw in item.get("destinations") or ():
        destination = _destination(raw)
        if destination is None:
            logger.warning("webhook_destination_unreadable", instance_ref=item[INSTANCE_REF])
            continue
        destinations.append(destination)
    stored_state = item.get(STATE_ATTRIBUTE)
    if stored_state is None:
        state = InstanceState.ACTIVE if item.get("active", True) is True else InstanceState.DISABLED
    else:
        state = InstanceState(stored_state)
    return WebhookInstance(
        instance_ref=_text(item, INSTANCE_REF),
        name=_text(item, "name"),
        owner=_owner(item.get("owner")),
        auth_tier=AuthTier(_text(item, "auth_tier")),
        protocol=_text(item, "protocol"),
        sender_kinds=_strings(item.get("sender_kinds")),
        destinations=tuple(destinations),
        state=state,
        topic_arns=_strings(item.get("topic_arns")),
    )


def _failed[T](result: OperationResult[Any], operation: str) -> OperationResult[T]:
    logger.warning("webhook_store_failed", operation=operation, status=result.status.value, error_code=result.error_code)
    return OperationResult.error(
        status=result.status,
        message="the webhook store is unavailable",
        error_code=result.error_code,
        retry_after=result.retry_after,
    )


def _relayed[T](result: OperationResult[Any]) -> OperationResult[T]:
    return OperationResult.error(
        result.status, result.message or "the webhook store refused", result.error_code, result.retry_after
    )


class RecordWebhookStore(WebhookStore, InstanceRecords):
    """Instances in the webhooks table: the data plane's reads and the control plane's reads and writes."""

    def __init__(self, records: RecordStore, table: RecordTable) -> None:
        self._records = records
        self._table = table

    async def record_by_ref(self, instance_ref: str) -> OperationResult[InstanceRecord]:
        """The admin's record of the instance with ``instance_ref``, read strongly consistent."""
        return await asyncio.to_thread(self._record_by_ref, instance_ref)

    async def all_records(self, max_items: int) -> OperationResult[tuple[InstanceRecord, ...]]:
        """Every instance with an ``instance_ref``, in no order."""
        return await asyncio.to_thread(self._all_records, max_items)

    async def observations(self, instance_ref: str) -> OperationResult[InstanceObservations]:
        """What the legacy route observed on the instance."""
        return await asyncio.to_thread(self._observations, instance_ref)

    async def update_guarded(
        self, record: InstanceRecord, fields: frozenset[InstanceField], *, revision: int, write_id: str
    ) -> OperationResult[InstanceRecord]:
        """Write ``fields`` of ``record``, guarded on ``revision``."""
        return await asyncio.to_thread(self._update_guarded, record, fields, revision, write_id)

    def _item_by_ref(self, instance_ref: str) -> OperationResult[dict[str, Any]]:
        """The stored item of ``instance_ref``: its key from the index, then the item by key, strongly consistent."""
        found = self._records.query(self._table, RecordQuery(partition=instance_ref, index="by_instance_ref", limit=2))
        if not found.is_success:
            return _failed(found, "instance_by_ref")
        items = [item for item in found.data or () if isinstance(item, Mapping) and isinstance(item.get(_URL_KEY), str)]
        if len(items) != 1:
            if items:
                logger.warning("webhook_instance_ref_ambiguous", instance_ref=instance_ref, count=len(items))
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        read = self._records.get(self._table, {_URL_KEY: items[0][_URL_KEY]})
        if read.status is OperationStatus.NOT_FOUND and read.error_code is None:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        if not read.is_success:
            return _failed(read, "instance_by_ref")
        if not isinstance(read.data, dict) or read.data.get(INSTANCE_REF) != instance_ref:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        return OperationResult.success(data=read.data)

    def _record_by_ref(self, instance_ref: str) -> OperationResult[InstanceRecord]:
        found = self._item_by_ref(instance_ref)
        if found.data is None:
            return _relayed(found)
        record = record_from_item(found.data)
        if record is None:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        return OperationResult.success(data=record)

    def _all_records(self, max_items: int) -> OperationResult[tuple[InstanceRecord, ...]]:
        result = self._records.read_all(self._table, max_items=max_items)
        if not result.is_success:
            if result.error_code == READ_LIMIT_EXCEEDED:
                logger.error("webhook_instances_over_limit", max_items=max_items)
                return OperationResult.permanent_error("the instances table is over its limit", READ_LIMIT_EXCEEDED)
            return _failed(result, "instance_read_all")
        items = [item for item in result.data or () if isinstance(item, Mapping)]
        records = tuple(record for item in items if (record := record_from_item(item)) is not None)
        if len(records) != len(items):
            logger.info("webhook_instances_without_ref_skipped", count=len(items) - len(records))
        return OperationResult.success(data=records)

    def _observations(self, instance_ref: str) -> OperationResult[InstanceObservations]:
        found = self._item_by_ref(instance_ref)
        if found.data is None:
            return _relayed(found)
        return OperationResult.success(data=_observations(found.data))

    def _update_guarded(
        self, record: InstanceRecord, fields: frozenset[InstanceField], revision: int, write_id: str
    ) -> OperationResult[InstanceRecord]:
        found = self._item_by_ref(record.instance_ref)
        if found.data is None:
            return _relayed(found)
        key = {_URL_KEY: found.data[_URL_KEY]}
        changes = [_field_change(record, name) for name in sorted(fields)]
        changes += [SetAttribute(REVISION_ATTRIBUTE, revision + 1), SetAttribute(LAST_WRITE_ID, write_id)]
        # An absent revision reads as 0; no writer stores 0, so the guard on 0 is the attribute's absence.
        expected = {REVISION_ATTRIBUTE: revision or None, INSTANCE_REF: record.instance_ref}
        written = self._records.update(self._table, key, changes, expected=expected)
        if not written.is_success and not (written.status is OperationStatus.NOT_FOUND and written.error_code is None):
            return _failed(written, "instance_update")
        stored = written.data if written.is_success and isinstance(written.data, Mapping) else None
        if stored is None:
            # The guard was unmet: another writer changed the record, or the SDK retried this call's own write.
            reread = self._records.get(self._table, key)
            mine = reread.is_success and isinstance(reread.data, Mapping) and reread.data.get(LAST_WRITE_ID) == write_id
            stored = reread.data if mine else None
        if stored is None:
            return OperationResult.success(data=None, message="guard lost")
        return OperationResult.success(data=record_from_item(stored))

    async def by_url_id(self, webhook_id: str) -> OperationResult[WebhookInstance]:
        """The provisioned instance behind a URL token."""
        return await asyncio.to_thread(self._by_url_id, webhook_id)

    async def by_ref(self, instance_ref: str) -> OperationResult[WebhookInstance]:
        """The provisioned instance with ``instance_ref``."""
        return await asyncio.to_thread(self._by_ref, instance_ref)

    def _by_url_id(self, webhook_id: str) -> OperationResult[WebhookInstance]:
        result = self._records.get(self._table, {"id": webhook_id})
        if result.status is OperationStatus.NOT_FOUND and result.error_code is None:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        if not result.is_success:
            return _failed(result, "instance_by_url_id")
        return self._read(result.data)

    def _by_ref(self, instance_ref: str) -> OperationResult[WebhookInstance]:
        result = self._records.query(self._table, RecordQuery(partition=instance_ref, index="by_instance_ref", limit=2))
        if not result.is_success:
            return _failed(result, "instance_by_ref")
        items = list(result.data or [])
        if len(items) != 1:
            if items:
                logger.warning("webhook_instance_ref_ambiguous", instance_ref=instance_ref, count=len(items))
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        return self._read(items[0])

    @staticmethod
    def _read(item: object) -> OperationResult[WebhookInstance]:
        if not isinstance(item, Mapping):
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        try:
            instance = instance_from_item(item)
        except ValueError as exc:
            logger.warning("webhook_instance_unreadable", instance_ref=item.get(INSTANCE_REF), reason=str(exc))
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        if instance is None:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such instance")
        return OperationResult.success(data=instance)


def _envelope_text(item: InboxItem) -> str:
    return json.dumps(item.envelope, ensure_ascii=False, separators=(",", ":"))


def _mutable_attributes(item: InboxItem) -> dict[str, Any]:
    attributes: dict[str, Any] = {
        "state": item.state.value,
        "owner": item.owner,
        "attempts": item.attempts,
        "done_targets": sorted(item.done_targets),
        "last_error": item.last_error.value if item.last_error is not None else None,
        "expires_at": item.expires_at,
        DUE_BUCKET: DUE_BUCKET_VALUE if item.state in DUE_STATES and item.due_at is not None else None,
        DUE_AT: item.due_at if item.state in DUE_STATES else None,
    }
    return attributes


def inbox_record(item: InboxItem) -> dict[str, Any]:
    """The stored shape of ``item``; absent attributes are left out, so the due index stays sparse."""
    record: dict[str, Any] = {
        _INBOX_KEY: item.key,
        INSTANCE_REF: item.instance_ref,
        "delivery_id": item.delivery_id,
        "protocol": item.protocol,
        "kind": item.kind.value,
        "envelope": _envelope_text(item),
        RECEIVED_AT: int(item.received_at.timestamp() * 1000),
        "expires_at": item.expires_at,
        "fingerprint": list(item.fingerprint),
        "subscribe_url": item.subscribe_url,
        **_mutable_attributes(item),
    }
    return {name: value for name, value in record.items() if value is not None}


def inbox_item(record: Mapping[str, Any]) -> InboxItem:
    """The item a stored record holds.

    Raises:
        ValueError: The record misses an attribute or holds an unknown value.
    """
    envelope = json.loads(_text(record, "envelope"))
    due_at = record.get(DUE_AT)
    owner = record.get("owner")
    return InboxItem(
        key=_text(record, _INBOX_KEY),
        instance_ref=_text(record, INSTANCE_REF),
        delivery_id=_text(record, "delivery_id"),
        protocol=_text(record, "protocol"),
        kind=ItemKind(_text(record, "kind")),
        envelope=envelope,
        received_at=datetime.fromtimestamp(_number(record.get(RECEIVED_AT)) / 1000, tz=UTC),
        expires_at=_number(record.get("expires_at")),
        state=ItemState(_text(record, "state")),
        owner=owner if isinstance(owner, str) else None,
        due_at=None if due_at is None else _number(due_at),
        attempts=_number(record.get("attempts")),
        done_targets=frozenset(_strings(record.get("done_targets"))),
        fingerprint=_strings(record.get("fingerprint")),
        subscribe_url=record.get("subscribe_url") if isinstance(record.get("subscribe_url"), str) else None,
        last_error=_outcome(record.get("last_error"), record.get(INSTANCE_REF)),
    )


def _outcome(value: object, instance_ref: object) -> DeliveryOutcome | None:
    """The stored outcome; one this release does not know reads as None and is logged."""
    if value is None:
        return None
    try:
        return DeliveryOutcome(str(value))
    except ValueError:
        logger.warning("webhook_delivery_outcome_unknown", instance_ref=instance_ref)
        return None


class RecordInboxStore(InboxStore):
    """The inbox in its own records table."""

    def __init__(self, records: RecordStore, table: RecordTable) -> None:
        self._records = records
        self._table = table

    async def insert(self, item: InboxItem) -> OperationResult[bool]:
        """Insert ``item`` only where its key is free."""
        return await asyncio.to_thread(self._insert, item)

    async def get(self, key: str) -> OperationResult[InboxItem]:
        """Read one item."""
        return await asyncio.to_thread(self._get, key)

    async def replace(self, current: InboxItem, new: InboxItem) -> OperationResult[InboxItem]:
        """Write ``new``'s changes, guarded on ``current``'s state and owner."""
        return await asyncio.to_thread(self._replace, current, new)

    async def due(self, now: datetime, limit: int) -> OperationResult[tuple[InboxItem, ...]]:
        """The due items, oldest first."""
        return await asyncio.to_thread(self._due, now, limit)

    async def by_instance(self, instance_ref: str, limit: int) -> OperationResult[tuple[InboxItem, ...]]:
        """The instance's last ``limit`` items, newest first."""
        return await asyncio.to_thread(self._by_instance, instance_ref, limit)

    def _insert(self, item: InboxItem) -> OperationResult[bool]:
        result = self._records.put_if_not_exists(self._table, inbox_record(item))
        if not result.is_success or not isinstance(result.data, bool):
            return _failed(result, "inbox_insert")
        return OperationResult.success(data=result.data)

    def _get(self, key: str) -> OperationResult[InboxItem]:
        result = self._records.get(self._table, {_INBOX_KEY: key})
        if result.status is OperationStatus.NOT_FOUND and result.error_code is None:
            return OperationResult.error(OperationStatus.NOT_FOUND, "no such item")
        if not result.is_success:
            return _failed(result, "inbox_get")
        if not isinstance(result.data, Mapping):
            return OperationResult.permanent_error(_UNREADABLE)
        try:
            return OperationResult.success(data=inbox_item(result.data))
        except (ValueError, TypeError) as exc:
            logger.warning("webhook_inbox_item_unreadable", reason=str(exc))
            return OperationResult.permanent_error(_UNREADABLE)

    def _replace(self, current: InboxItem, new: InboxItem) -> OperationResult[InboxItem]:
        if new.key != current.key:
            raise ValueError("an item's key never changes")
        wanted = _mutable_attributes(new)
        changes: list[SetAttribute | RemoveAttribute] = [
            SetAttribute(name, wanted[name]) if wanted[name] is not None else RemoveAttribute(name) for name in _MUTABLE
        ]
        envelope_changed = new.envelope != current.envelope
        if envelope_changed:
            changes.append(SetAttribute("envelope", _envelope_text(new)))
        result = self._records.update(
            self._table,
            {_INBOX_KEY: current.key},
            changes,
            expected={"state": current.state.value, "owner": current.owner},
        )
        if result.is_success and result.data is not None:
            return OperationResult.success(data=new)
        if not result.is_success and not (result.status is OperationStatus.NOT_FOUND and result.error_code is None):
            return _failed(result, "inbox_replace")
        # The guard was unmet: either another worker owns the item, or the SDK retried our own write.
        stored = self._get(current.key)
        if (
            stored.is_success
            and stored.data is not None
            and _mutable_attributes(stored.data) == wanted
            and (not envelope_changed or stored.data.envelope == new.envelope)
        ):
            return OperationResult.success(data=new)
        return OperationResult.success(data=None, message="guard lost")

    def _due(self, now: datetime, limit: int) -> OperationResult[tuple[InboxItem, ...]]:
        query = RecordQuery(
            partition=DUE_BUCKET_VALUE,
            index="by_due",
            sort=SortCondition(SortOperator.LT, int(now.timestamp()) + 1),
            limit=limit,
        )
        return self._items(query, "inbox_due")

    def _by_instance(self, instance_ref: str, limit: int) -> OperationResult[tuple[InboxItem, ...]]:
        query = RecordQuery(partition=instance_ref, index="by_instance", limit=limit, order=SortOrder.DESC)
        return self._items(query, "inbox_by_instance")

    def _items(self, query: RecordQuery, operation: str) -> OperationResult[tuple[InboxItem, ...]]:
        result = self._records.query(self._table, query)
        if not result.is_success:
            return _failed(result, operation)
        items: list[InboxItem] = []
        for record in result.data or ():
            try:
                items.append(inbox_item(record))
            except (ValueError, TypeError) as exc:
                logger.warning("webhook_inbox_item_unreadable", reason=str(exc))
        return OperationResult.success(data=tuple(items))
