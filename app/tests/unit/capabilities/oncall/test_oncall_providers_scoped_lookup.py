"""Unit tests for the scoped on-call providers: the lookup reads stored swaps only with the switch on.

A real svcs container over the fake service registry (in-memory record store, audit trail and
authorizer) stands in for an entry point's scope, and the rotation files are the ones the image
ships. Settings are passed in rather than read from files. The swap is made by the member scheduled
on the next shift of the first loaded rotation, which self-service allows without a granted
permission, so the test does not depend on the fake authorizer's grants.
"""

from datetime import UTC, datetime

import pytest
import svcs

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.oncall.api import PersonKey, build_rotation_admin
from capabilities.oncall.domain import OnCallPerson, shift_windows
from capabilities.oncall.providers import build_oncall_lookup, get_rotation_schedules
from capabilities.oncall.settings import OnCallSettings
from contracts.security import ActorKind, ActorReference
from contracts.workplace import WorkplaceSystem
from tests.fixtures.service_registry import build_fake_service_registry

pytestmark = pytest.mark.unit

TEAM = "T0TEAM"


def _subject(person: OnCallPerson) -> str:
    assert person.account is not None
    return str(person.account.account_id)


@pytest.mark.parametrize(("switch", "swapped"), [(False, False), (True, True)])
async def test_the_scoped_lookup_applies_a_stored_swap_only_with_the_switch_on(switch: bool, swapped: bool) -> None:
    """A swap of the next shift is stored either way; the schedule shows it only when managed_overrides is on."""
    schedule = get_rotation_schedules()[0]
    rotation = schedule.rotations[0]
    _, upcoming = shift_windows(rotation, datetime.now(UTC), 1)[:2]
    substitute = next(member for member in rotation.members if member != upcoming.person)
    actor = ActorReference(kind=ActorKind.USER, issuer=f"slack:{TEAM}", subject=_subject(upcoming.person))
    settings = OnCallSettings(managed_overrides=switch)

    with svcs.Container(build_fake_service_registry(configured_tenants={WorkplaceSystem.SLACK: TEAM})) as services:
        admin = build_rotation_admin(services)
        written = await admin.swap(
            AuditCaller(actor=actor, surface=AuditSurface.CHAT),
            schedule.reference.id,
            upcoming.start.date(),
            PersonKey(issuer=f"slack:{TEAM}", subject=_subject(substitute)),
            based_on=0,
        )
        read = await build_oncall_lookup(services, settings).get_schedule(schedule.reference, horizon_weeks=1)

    assert written.is_success, written.message
    assert read.data is not None
    shift = next(s for s in read.data.shifts if s.start == upcoming.start)
    assert (shift.person == substitute) is swapped
    assert (shift.swapped_from == upcoming.person) is swapped
