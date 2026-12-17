"""A rotation, actors and a RotationAdmin over in-memory managed content, for the override and time-off tests.

The writers are the real ``ManagedWriter`` over an in-memory record store, audit trail and a static
authorizer, so the kinds' set checks, object checks, expiry and audit run as in production. The clock
is settable, so a shift is future, in progress or past by moving it.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.managed_content.service import ManagedWriter
from capabilities.managed_content.settings import ManagedContentSettings
from capabilities.managed_content.store import VersionStore, managed_content_table
from capabilities.oncall.domain import MANAGE_PERMISSION, Account, Coverage, OnCallPerson, Rotation
from capabilities.oncall.schemas import PersonKey
from capabilities.oncall.store import RotationAdmin, override_kind, time_off_kind
from contracts.security import ActorKind, ActorReference
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.fixtures.static_authorizer import StaticAuthorizer

TORONTO = ZoneInfo("America/Toronto")
HALIFAX = ZoneInfo("America/Halifax")
TEAM = "T0TEAM"
WORKSPACE = f"slack:{TEAM}"
HANDLE = "cl-atc-website"
# Monday 2027-01-04 09:00 Toronto; Alice, Bob, Carol take one week each; Carol works from Halifax.
START = datetime(2027, 1, 4, 9, tzinfo=TORONTO)


def _person(user_id: str) -> OnCallPerson:
    return OnCallPerson(email=None, account=Account("slack", None, user_id))


ALICE, BOB, CAROL = _person("UALICE"), _person("UBOB"), _person("UCAROL")
ROTATION = Rotation(
    name="CanadaLogin website ATC",
    members=(ALICE, BOB, CAROL),
    weeks_per_shift=1,
    start=START,
    coverage=Coverage(weekdays=frozenset({1, 2, 3, 4, 5}), start=time(9), end=time(17)),
    member_zones=((CAROL, HALIFAX),),
)


def key(user_id: str) -> PersonKey:
    """The stored key of a Slack user of the team."""
    return PersonKey(issuer=f"slack:{TEAM}", subject=user_id)


def caller(user_id: str) -> AuditCaller:
    """A Slack caller of the team."""
    return AuditCaller(
        actor=ActorReference(kind=ActorKind.USER, issuer=f"slack:{TEAM}", subject=user_id), surface=AuditSurface.CHAT
    )


ADMIN = "UADMIN"


class Clock:
    """A settable clock."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def build_admin(
    clock: Clock,
    *,
    records: InMemoryRecordStore | None = None,
    audit: InMemoryAuditTrail | None = None,
    retention_days: int = 90,
    ids: tuple[str, ...] = ("a1", "a2", "a3"),
    granted: tuple[ActorReference, ...] = (),
) -> RotationAdmin:
    """A RotationAdmin for ``ROTATION`` under ``HANDLE``; ``UADMIN`` and the ``granted`` actors hold the manage permission."""
    store = records or InMemoryRecordStore()
    trail = audit or InMemoryAuditTrail()
    authorizer = StaticAuthorizer(tuple((actor, MANAGE_PERMISSION) for actor in (caller(ADMIN).actor, *granted)))
    settings = ManagedContentSettings()
    overrides = override_kind(ROTATION, clock=clock, retention_days=retention_days, workspace=WORKSPACE)
    time_off = time_off_kind((ROTATION,), clock=clock, workspace=WORKSPACE)
    queue = list(ids)

    def writer(kind, table):  # type: ignore[no-untyped-def]
        return ManagedWriter(
            kind,
            versions=VersionStore(store, managed_content_table(table)),
            audit=trail,
            authorizer=authorizer,
            settings=settings,
            clock=clock,
        )

    return RotationAdmin(
        {HANDLE: ROTATION},
        overrides={HANDLE: writer(overrides, settings.expiring_table_name)},
        time_off=writer(time_off, settings.expiring_table_name),
        clock=clock,
        workspace=WORKSPACE,
        new_id=lambda: queue.pop(0),
    )


def local(day: date, hour: int, zone: ZoneInfo = TORONTO) -> datetime:
    """``hour`` o'clock on ``day`` in ``zone``."""
    return datetime.combine(day, time(hour), tzinfo=zone)
