"""QueueService conformance: the in-memory fake and the SQS adapter behave alike.

Each case runs through ``any_queue`` against both implementations. The harness lets time
pass (a manual clock for the fake, real sleeps on moto), so visibility, delay and the move to
the dead-letter queue are asserted through what a later receive returns, never through
internals of either implementation.
"""

from datetime import UTC, datetime

import pytest

from contracts.queue import QueueMessage, ReceivedMessage, parse_message
from tests.integration.infrastructure.queue.conftest import MAX_RECEIVE_COUNT, VISIBILITY_SECONDS, QueueHarness

_PAST_VISIBILITY = VISIBILITY_SECONDS + 0.3


def _message(number: int = 1) -> QueueMessage:
    return QueueMessage(
        id=f"conformance:item-{number}",
        source="tests.queue",
        type="tests.queue.ping.v1",
        subject=f"item:{number}",
        time=datetime(2026, 12, 17, 18, 0, tzinfo=UTC),
    )


def _receive(harness: QueueHarness, max_messages: int = 10) -> tuple[ReceivedMessage, ...]:
    result = harness.queue.receive(max_messages=max_messages, wait_seconds=0)
    assert result.is_success, result.message
    return result.data or ()


def _send(harness: QueueHarness, message: QueueMessage, delay_seconds: int = 0) -> None:
    result = harness.queue.send(message, delay_seconds=delay_seconds)
    assert result.is_success, result.message


def test_a_sent_message_is_received_once_with_receive_count_one(any_queue: QueueHarness):
    _send(any_queue, _message())

    (received,) = _receive(any_queue)

    assert parse_message(received.body) == _message()
    assert received.receive_count == 1
    assert _receive(any_queue) == ()


def test_a_deleted_message_does_not_return(any_queue: QueueHarness):
    _send(any_queue, _message())
    (received,) = _receive(any_queue)

    assert any_queue.queue.delete(received.receipt).is_success
    any_queue.wait(_PAST_VISIBILITY)

    assert _receive(any_queue) == ()


def test_an_undeleted_message_returns_after_the_visibility_timeout(any_queue: QueueHarness):
    _send(any_queue, _message())
    _receive(any_queue)

    any_queue.wait(_PAST_VISIBILITY)
    (again,) = _receive(any_queue)

    assert parse_message(again.body) == _message()
    assert again.receive_count == 2


def test_change_visibility_to_zero_hands_the_message_back_at_once(any_queue: QueueHarness):
    _send(any_queue, _message())
    (received,) = _receive(any_queue)

    assert any_queue.queue.change_visibility(received.receipt, 0).is_success
    (again,) = _receive(any_queue)

    assert again.receive_count == 2


def test_change_visibility_extends_the_hold(any_queue: QueueHarness):
    _send(any_queue, _message())
    (received,) = _receive(any_queue)

    assert any_queue.queue.change_visibility(received.receipt, 3).is_success
    any_queue.wait(_PAST_VISIBILITY)

    assert _receive(any_queue) == ()


def test_a_message_moves_to_the_dead_letter_queue_after_max_receive_count(any_queue: QueueHarness):
    _send(any_queue, _message())
    for _ in range(MAX_RECEIVE_COUNT):
        assert len(_receive(any_queue)) == 1
        any_queue.wait(_PAST_VISIBILITY)

    assert _receive(any_queue) == ()
    assert [parse_message(body) for body in any_queue.dead_letter_bodies()] == [_message()]


def test_a_delayed_message_is_held_until_the_delay_passes(any_queue: QueueHarness):
    _send(any_queue, _message(), delay_seconds=1)

    assert _receive(any_queue) == ()
    any_queue.wait(1.3)
    (received,) = _receive(any_queue)

    assert parse_message(received.body) == _message()


def test_receive_returns_at_most_max_messages(any_queue: QueueHarness):
    for number in range(3):
        _send(any_queue, _message(number))

    assert 1 <= len(_receive(any_queue, max_messages=2)) <= 2


@pytest.mark.parametrize("delay", [-1, 901])
def test_a_delay_outside_zero_to_900_seconds_is_refused(any_queue: QueueHarness, delay: int):
    with pytest.raises(ValueError, match="delay"):
        any_queue.queue.send(_message(), delay_seconds=delay)


@pytest.mark.parametrize("seconds", [-1, 43201])
def test_a_visibility_outside_zero_to_twelve_hours_is_refused(any_queue: QueueHarness, seconds: int):
    with pytest.raises(ValueError, match="visibility"):
        any_queue.queue.change_visibility("receipt", seconds)


@pytest.mark.parametrize("max_messages", [0, 11])
def test_a_receive_batch_outside_one_to_ten_is_refused(any_queue: QueueHarness, max_messages: int):
    with pytest.raises(ValueError, match="max_messages"):
        any_queue.queue.receive(max_messages=max_messages, wait_seconds=0)
