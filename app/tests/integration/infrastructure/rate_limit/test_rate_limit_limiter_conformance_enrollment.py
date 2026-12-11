"""Enrollment check for the RateLimiter conformance suite.

``rate_limiter`` is parametrized over the implementations listed in
``rate_limiter_implementations``. This test compares that list with every
concrete production class that explicitly subclasses RateLimiter, so a new
adapter or fake that is not added to the fixtures fails here rather than
silently skipping the conformance cases.
"""

from contracts.security import RateLimiter
from tests.fixtures.conformance import concrete_production_subclasses


def test_conformance_fixture_covers_every_rate_limiter_implementation(rate_limiter_implementations):
    assert set(rate_limiter_implementations) == concrete_production_subclasses(RateLimiter)
