"""Unit tests for the admin read model: an unknown state, auth tier or protocol is never defaulted.

Instances are seeded into ``InMemoryRecordStore`` with values the code does not know. Assertions check
that the record is still listed, names what it cannot read, and that every write to it is refused,
audited and leaves the stored item as it was.
"""

from decimal import Decimal
from typing import Any

import pytest
import structlog

from capabilities.audit.api import AuditOutcome
from capabilities.webhooks.domain.admin import InstanceField, InstancePatch
from capabilities.webhooks.domain.kinds import PROTOCOLS, InstanceState
from capabilities.webhooks.entrypoints.http import build_protocols
from capabilities.webhooks.service import sns_sender_accounts
from capabilities.webhooks.settings import get_webhooks_settings
from contracts.operations.codes import ErrorCode
from tests.unit.capabilities.webhooks.admin_fakes import CALLER, admin, named, stored_instance

pytestmark = pytest.mark.unit

_RENAME = InstancePatch(fields=frozenset({InstanceField.NAME}), name="renamed")


@pytest.mark.parametrize(
    ("overrides", "unreadable"),
    [
        pytest.param({"state": "paused"}, "state", id="unknown-state"),
        pytest.param({"active": "yes"}, "state", id="legacy-flag-not-a-boolean"),
        pytest.param({"auth_tier": "strict"}, "auth_tier", id="unknown-auth-tier"),
        pytest.param({"auth_tier": None}, "auth_tier", id="missing-auth-tier"),
        pytest.param({"protocol": "carrier_pigeon"}, "protocol", id="unknown-protocol"),
        pytest.param({"protocol": ["aws_sns"]}, "protocol", id="protocol-stored-as-a-list"),
        pytest.param({"protocol": {"name": "aws_sns"}}, "protocol", id="protocol-stored-as-a-map"),
        pytest.param({"revision": "three"}, "revision", id="unreadable-revision"),
    ],
)
async def test_an_unknown_value_is_listed_as_unreadable_and_every_write_is_refused(
    overrides: dict[str, Any], unreadable: str
) -> None:
    made = admin(stored_instance(**overrides))
    before = made.stored()

    page = await made.service.list_instances()
    writes = [
        await made.service.update(CALLER, "ref-1", _RENAME, if_match=named(3)),
        await made.service.disable(CALLER, "ref-1"),
        await made.service.enable(CALLER, "ref-1"),
    ]

    assert page.data is not None
    assert unreadable in page.data.records[0].unreadable
    assert [result.error_code for result in writes] == [ErrorCode.INVALID_STATE] * 3
    assert made.stored() == before
    assert [(event.outcome, event.error_code) for event in made.audit.events] == [
        (AuditOutcome.REFUSED, ErrorCode.INVALID_STATE)
    ] * 3


@pytest.mark.parametrize(
    "destinations",
    [
        pytest.param(Decimal(7), id="a-number"),
        pytest.param("slack", id="a-string"),
        pytest.param({"system": "slack", "conversation_id": "C1"}, id="a-map"),
    ],
)
async def test_destinations_that_are_not_a_list_are_dropped_and_the_record_stays_listed(destinations: object) -> None:
    """Destinations are optional: a stored value of the wrong shape is dropped and logged, never iterated."""
    made = admin(stored_instance(destinations=destinations))

    with structlog.testing.capture_logs() as logs:
        page = await made.service.list_instances()

    assert page.data is not None
    record = page.data.records[0]
    assert (record.destinations, record.unreadable) == ((), frozenset())
    assert [log["attributes"] for log in logs if log["event"] == "webhook_instance_attributes_dropped"] == [["destinations"]]


async def test_the_legacy_flag_decides_the_state_until_state_is_written() -> None:
    made = admin(stored_instance(active=False))

    got = await made.service.get("ref-1")

    assert got.data is not None and got.data.state is InstanceState.DISABLED


async def test_a_record_without_a_protocol_is_a_readable_legacy_instance_the_admin_can_disable() -> None:
    """The upgrade wrote the record and no protocol was assigned yet: it is listed and can be disabled."""
    made = admin(stored_instance(protocol=None, sender_kinds=None, owner=None))

    got = await made.service.get("ref-1")
    disabled = await made.service.disable(CALLER, "ref-1")

    assert got.data is not None and (got.data.protocol, got.data.unreadable) == (None, frozenset())
    assert disabled.is_success
    assert made.stored()["state"] == "disabled"


async def test_an_absent_revision_reads_as_zero_and_its_first_write_stores_one() -> None:
    made = admin(stored_instance(revision=None))

    got = await made.service.get("ref-1")
    written = await made.service.update(CALLER, "ref-1", _RENAME, if_match=named(0))

    assert got.data is not None and got.data.revision == 0
    assert written.is_success
    assert made.stored()["revision"] == 1


def test_the_known_protocols_are_the_ones_ingress_serves() -> None:
    """The read model's closed set and the ingress route's protocols are the same names."""
    assert set(build_protocols(object(), get_webhooks_settings(), sns_sender_accounts())) == PROTOCOLS  # type: ignore[arg-type]
