"""Queue contract: the QueueService Protocol, the message envelope, the outbox facade and the handler registry."""

from contracts.queue.message import SPEC_VERSION, TYPE_PATTERN, MessageParseError, QueueMessage, encode_message, parse_message
from contracts.queue.outbox import Outbox, OutboxEntry, outbox_table
from contracts.queue.registry import (
    DuplicateQueueHandlerError,
    QueueHandler,
    QueueHandlerRegistry,
    QueueHandlerTable,
    QueueRegistration,
    check_registration,
)
from contracts.queue.service import (
    MAX_DELAY_SECONDS,
    MAX_RECEIVE_BATCH,
    MAX_VISIBILITY_SECONDS,
    MAX_WAIT_SECONDS,
    DeadLetterRedrive,
    QueueService,
    ReceivedMessage,
    RedriveStarted,
    check_delay,
    check_receive,
    check_visibility,
)

__all__ = [
    "MAX_DELAY_SECONDS",
    "MAX_RECEIVE_BATCH",
    "MAX_VISIBILITY_SECONDS",
    "MAX_WAIT_SECONDS",
    "SPEC_VERSION",
    "TYPE_PATTERN",
    "DeadLetterRedrive",
    "DuplicateQueueHandlerError",
    "MessageParseError",
    "Outbox",
    "OutboxEntry",
    "QueueHandler",
    "QueueHandlerRegistry",
    "QueueHandlerTable",
    "QueueMessage",
    "QueueRegistration",
    "QueueService",
    "ReceivedMessage",
    "RedriveStarted",
    "check_delay",
    "check_receive",
    "check_registration",
    "check_visibility",
    "encode_message",
    "outbox_table",
    "parse_message",
]
