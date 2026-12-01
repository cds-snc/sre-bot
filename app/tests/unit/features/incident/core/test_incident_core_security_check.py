"""check_security_confirmation: the one check before incident content reaches a model.

Runs over the in-memory incident store and the real store over in-memory records.
``_Incidents`` counts flag reads and can fail them. Only a successful read of false,
or the responder's confirmation, allows the call.
"""

from typing import Any

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.api import IncidentStore, SecurityCheck, check_security_confirmation
from features.incident.core.store import incidents_table
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import SLACK_TENANT, incident_on, record_incident_store

pytestmark = pytest.mark.unit

INCIDENT_ID = "inc-uuid-1"
CHANNEL_ID = "C123"


class _Incidents(InMemoryIncidentStore):
    """Holds the one incident and counts security flag reads; ``failure`` fails each read."""

    def __init__(self, *, security_incident: bool = False, failure: OperationResult[bool] | None = None) -> None:
        super().__init__()
        self.seed(incident_on(CHANNEL_ID, INCIDENT_ID, security_incident=security_incident))
        self._failure = failure
        self.reads: list[str] = []

    async def read_security_flag(self, incident_id: str) -> OperationResult[bool]:
        self.reads.append(incident_id)
        return self._failure if self._failure is not None else await super().read_security_flag(incident_id)


def _stored(**overrides: Any) -> IncidentStore:
    """The real store over one legacy item, stored without a security flag unless given."""
    item: dict[str, Any] = {
        "id": INCIDENT_ID,
        "channel_id": CHANNEL_ID,
        "name": "Legacy incident",
        "user_id": "U0DECLARER",
        "status": "Open",
        "created_at": "1760536800.0",
        **overrides,
    }
    records = InMemoryRecordStore()
    table = incidents_table("incidents")
    assert records.put(table, item).is_success
    return record_incident_store(records, table=table, tenants={WorkplaceSystem.SLACK: SLACK_TENANT})


async def test_an_incident_that_is_not_a_security_incident_is_allowed() -> None:
    incidents = _Incidents()

    check = await check_security_confirmation(incidents, INCIDENT_ID, confirmed=False)

    assert check == SecurityCheck(allowed=True)
    assert incidents.reads == [INCIDENT_ID]


async def test_a_security_incident_is_refused_with_no_failed_read() -> None:
    """The flag was read, so the caller can say the incident is a security incident."""
    check = await check_security_confirmation(_Incidents(security_incident=True), INCIDENT_ID, confirmed=False)

    assert check == SecurityCheck(allowed=False)


@pytest.mark.parametrize(
    "failure",
    [
        OperationResult[bool].transient_error(message="throttled", error_code="THROTTLED"),
        OperationResult[bool].permanent_error(message="unreadable", error_code=ErrorCode.INCIDENT_RECORD_UNREADABLE),
        OperationResult[bool].error(OperationStatus.NOT_FOUND, message="gone", error_code=ErrorCode.NOT_AN_INCIDENT),
    ],
    ids=["transient", "unreadable", "not-found"],
)
async def test_a_flag_that_cannot_be_read_is_refused_with_the_failed_read(failure: OperationResult[bool]) -> None:
    """A failed read is never taken for false, and is handed back for the caller to log."""
    check = await check_security_confirmation(_Incidents(failure=failure), INCIDENT_ID, confirmed=False)

    assert check.allowed is False
    assert check.failed_read is failure


async def test_a_successful_read_without_a_flag_is_refused() -> None:
    """Only false allows; a success carrying nothing is not false."""
    check = await check_security_confirmation(
        _Incidents(failure=OperationResult[bool].success(data=None)), INCIDENT_ID, confirmed=False
    )

    assert check == SecurityCheck(allowed=False)


@pytest.mark.parametrize("security_incident", [True, False])
async def test_a_confirmation_allows_and_reads_no_flag(security_incident: bool) -> None:
    """Confirmation is explicit consent, so an unreadable flag cannot block a confirmed call."""
    incidents = _Incidents(security_incident=security_incident)

    check = await check_security_confirmation(incidents, INCIDENT_ID, confirmed=True)

    assert check == SecurityCheck(allowed=True)
    assert incidents.reads == []


async def test_a_legacy_incident_stored_without_the_flag_is_allowed() -> None:
    assert await check_security_confirmation(_stored(), INCIDENT_ID, confirmed=False) == SecurityCheck(allowed=True)


async def test_a_legacy_incident_stored_as_a_security_incident_is_refused() -> None:
    check = await check_security_confirmation(_stored(security_incident=True), INCIDENT_ID, confirmed=False)

    assert check == SecurityCheck(allowed=False)
