"""Enrollment check for the QueueService conformance suite.

``any_queue`` is parametrized over the implementations listed in
``queue_service_implementations``. This test compares that list with every concrete
production class that explicitly subclasses QueueService, so a new adapter or fake that is
not added to the fixture fails here rather than silently skipping the conformance cases.
"""

from contracts.queue import QueueService
from tests.fixtures.conformance import concrete_production_subclasses


def test_conformance_fixture_covers_every_queue_service_implementation(queue_service_implementations):
    assert set(queue_service_implementations) == concrete_production_subclasses(QueueService)
