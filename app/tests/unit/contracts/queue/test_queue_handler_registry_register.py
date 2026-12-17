"""The queue handler registry: one handler per message type, refused at registration otherwise.

The registry is filled at startup through the register_queue_handlers hook, so a duplicate
raising here stops the startup. Handlers are plain async stubs; the tests read the registry
back rather than dispatching anything.
"""

import pytest

from contracts.operations import OperationResult
from contracts.queue import DuplicateQueueHandlerError, QueueHandlerTable, QueueMessage


async def _handler(message: QueueMessage) -> OperationResult[None]:
    return OperationResult.success()


async def _other(message: QueueMessage) -> OperationResult[None]:
    return OperationResult.success()


def test_a_registered_handler_is_found_by_its_type():
    table = QueueHandlerTable()

    table.register(message_type="incident.declare.later_part.v1", claim_prefix="incident:later_part", handler=_handler)

    registration = table.get("incident.declare.later_part.v1")
    assert registration is not None
    assert registration.handler is _handler
    assert registration.claim_prefix == "incident:later_part"
    assert table.types() == frozenset({"incident.declare.later_part.v1"})


def test_a_second_handler_for_one_type_is_refused():
    table = QueueHandlerTable()
    table.register(message_type="incident.declare.later_part.v1", claim_prefix="incident:later_part", handler=_handler)

    with pytest.raises(DuplicateQueueHandlerError, match=r"incident\.declare\.later_part\.v1"):
        table.register(message_type="incident.declare.later_part.v1", claim_prefix="incident:other", handler=_other)


def test_an_unregistered_type_has_no_handler():
    assert QueueHandlerTable().get("incident.declare.later_part.v1") is None


@pytest.mark.parametrize("message_type", ["incident.declare", "Incident.Declare.v1"])
def test_a_malformed_message_type_is_refused(message_type: str):
    with pytest.raises(ValueError):
        QueueHandlerTable().register(message_type=message_type, claim_prefix="incident:x", handler=_handler)


@pytest.mark.parametrize("claim_prefix", ["", "incident", "Incident:x", "incident:x:y:"])
def test_a_claim_prefix_not_feature_colon_intent_is_refused(claim_prefix: str):
    with pytest.raises(ValueError, match="claim_prefix"):
        QueueHandlerTable().register(message_type="incident.declare.later_part.v1", claim_prefix=claim_prefix, handler=_handler)
