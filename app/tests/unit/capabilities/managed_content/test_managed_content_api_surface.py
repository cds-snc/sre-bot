"""Behavior tests for the managed content capability's public surface.

The provider is resolved over the fake service registry, whose records contract is the in-memory
store and whose authorizer grants nothing, so the test proves a caller holding only a service
resolver gets a writer for the table its kind's retention picks, refused without the permission.
"""

import pytest
import svcs

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.managed_content.api import ItemKey, ManagedWriter, build_managed_writer
from contracts.operations import ErrorCode
from tests.fixtures.service_registry import build_fake_service_registry
from tests.unit.capabilities.managed_content.kinds import ADMIN, LEAVE, NOTES

pytestmark = pytest.mark.unit


async def test_the_provider_builds_a_writer_that_reads_and_authorizes() -> None:
    """The writer reads an empty scope and refuses a write the authorizer does not grant."""
    with svcs.Container(build_fake_service_registry()) as services:
        notes = build_managed_writer(NOTES, services)
        leave = build_managed_writer(LEAVE, services)

        listed = await notes.list_scope("team-a")
        refused = await leave.write(
            AuditCaller(actor=ADMIN, surface=AuditSurface.CHAT),
            ItemKey(scope="team-a", item_id="u1-1"),
            {"member": "U1", "last_day": "2027-01-08"},
        )

    assert isinstance(notes, ManagedWriter) and notes.kind is NOTES
    assert listed.is_success and listed.data == ()
    assert refused.error_code == ErrorCode.PERMISSION_DENIED
