"""The [rate_limit] slice: its defaults, and the limit strings it accepts and refuses at boot.

Slices are built from keyword arguments, so no environment or file is read.
"""

import pytest

from contracts.configuration import ConfigurationError
from contracts.security import RatePolicy
from server.security.settings import RateLimitSettings, rate_policy

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("limit", "amount", "per_seconds"),
    [("60/minute", 60, 60), ("5/second", 5, 1), ("1000/hour", 1000, 3600), ("1/day", 1, 86400)],
)
def test_a_limit_reads_as_an_amount_per_window(limit: str, amount: int, per_seconds: int) -> None:
    assert rate_policy(limit, scope="anonymous") == RatePolicy(amount, per_seconds, "anonymous")


@pytest.mark.parametrize(
    "limit", ["", "60", "0/minute", "-1/minute", "60/minutes", "60 per minute", "1.5/minute", "60/minute\n", "٦/minute"]
)
@pytest.mark.parametrize("field", ["anonymous", "principal", "health", "legacy_webhook"])
def test_a_malformed_limit_is_refused(field: str, limit: str) -> None:
    with pytest.raises(ConfigurationError, match=field):
        RateLimitSettings(**{field: limit})
