"""Unit tests for the configuration phase's rule that the queue needs the scheduler.

The outbox relay is a scheduler job, so a queue switched on with the scheduler off would leave
every outbox entry pending. Both slices are built with model_construct, so neither the
environment nor a .env file can change them. The failure must name both keys.
"""

import pytest

from contracts.configuration import ConfigurationError
from infrastructure.queue.settings import QueueSettings
from jobs.settings import SchedulerSettings
from server.configuration.host_configuration import validate_queue_scheduler

pytestmark = pytest.mark.unit


def test_the_queue_on_with_the_scheduler_off_fails_boot_naming_both_keys():
    with pytest.raises(ConfigurationError) as raised:
        validate_queue_scheduler(QueueSettings.model_construct(enabled=True), SchedulerSettings.model_construct(enabled=False))

    assert "[queue] enabled" in str(raised.value)
    assert "[scheduler] enabled" in str(raised.value)


@pytest.mark.parametrize(
    ("queue_enabled", "scheduler_enabled"),
    [(False, False), (False, True), (True, True)],
    ids=["both_off", "scheduler_only", "both_on"],
)
def test_every_other_combination_boots(queue_enabled: bool, scheduler_enabled: bool):
    validate_queue_scheduler(
        QueueSettings.model_construct(enabled=queue_enabled), SchedulerSettings.model_construct(enabled=scheduler_enabled)
    )
