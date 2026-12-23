"""Every published schedule system has a source in the process-wide lookup.

``list_schedules`` answers without a vendor call for both sources, so a system without a source
shows as ``ADAPTER_NOT_FOUND``.
"""

import pytest

from capabilities.oncall.api import SCHEDULE_SYSTEMS, get_oncall_lookup
from contracts.operations.codes import ErrorCode

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("system", sorted(SCHEDULE_SYSTEMS))
async def test_every_published_system_has_a_source(system: str) -> None:
    assert (await get_oncall_lookup().list_schedules(system)).is_success


async def test_a_system_that_is_not_published_has_none() -> None:
    result = await get_oncall_lookup().list_schedules("unknown")

    assert result.error_code == ErrorCode.ADAPTER_NOT_FOUND
