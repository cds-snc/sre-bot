"""Plans one legacy webhook record's upgrade to the instance shape.

The pure half of the legacy data upgrade (decisions/incident-management.md Migration,
decisions/webhooks.md section 10). It writes the record's shape only: a reference, the tier, the
destination and a version marker, and adds 1 to the revision. It never writes ``state``, so readers
keep their fallback: ``state`` when the record holds it, otherwise the legacy ``active`` flag. It
writes no owner, which would be guessed, and no protocol, kinds or topics, which are learned from
traffic, so an upgraded record stays on the legacy path. A value it cannot map is reported,
never guessed. TODO(TASK-37.6.2): delete with the upgrade job.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from capabilities.webhooks.domain.kinds import REVISION_ATTRIBUTE, AuthTier
from contracts.records import ExpectedValue, IncrementAttribute, RecordChange, SetAttribute
from contracts.workplace import WorkplaceSystem

# A version marker stored data depends on: a record at or above it is never written again.
RECORD_VERSION = 1

_ALERT = "alert"


@dataclass(frozen=True)
class InstanceUpgrade:
    """One guarded update: the record's key, its changes with the marker last, and its equality guard.

    ``key`` is the URL token, so it is kept out of ``repr`` and never logged.
    """

    key: str
    changes: tuple[RecordChange, ...]
    expected: Mapping[str, ExpectedValue]

    def __repr__(self) -> str:
        return f"InstanceUpgrade(changes={len(self.changes)})"


@dataclass(frozen=True)
class UnreadableInstance:
    """A record the upgrade cannot map, named by its creation time and the first bad attribute."""

    created_at: str
    field: str


def plan_instance_upgrade(
    item: Mapping[str, Any], tenant: str, *, new_ref: Callable[[], str]
) -> InstanceUpgrade | UnreadableInstance | None:
    """Return the update for a legacy record, None when it is already at the marker."""
    version = item.get("record_version")
    if version is not None:
        return None if _at_marker(version) else _unreadable(item, "record_version")
    if item.get("instance_ref") is not None:
        return _unreadable(item, "instance_ref")
    for name in ("id", "channel", "name"):
        value = item.get(name)
        if not isinstance(value, str) or not value.strip():
            return _unreadable(item, name)
    if not isinstance(item.get("active"), bool):
        return _unreadable(item, "active")
    hook_type = item.get("hook_type")
    if hook_type is not None and not isinstance(hook_type, str):
        return _unreadable(item, "hook_type")
    destination = {
        "system": WorkplaceSystem.SLACK.value,
        "tenant": tenant,
        "conversation_id": item["channel"],
        # The legacy route adds the incident buttons to "alert", its default for a missing type.
        "triage": hook_type is None or hook_type == _ALERT,
    }
    return InstanceUpgrade(
        key=item["id"],
        changes=(
            SetAttribute("instance_ref", new_ref()),
            SetAttribute("auth_tier", AuthTier.LEGACY.value),
            SetAttribute("destinations", [destination]),
            IncrementAttribute(REVISION_ATTRIBUTE, 1),
            SetAttribute("record_version", RECORD_VERSION),
        ),
        expected={"record_version": None, "instance_ref": None, "channel": item["channel"], "hook_type": hook_type},
    )


def _at_marker(version: object) -> bool:
    """Whether ``version`` is a whole number at or above the marker."""
    if isinstance(version, bool) or not isinstance(version, int | Decimal):
        return False
    if isinstance(version, Decimal) and (not version.is_finite() or version != version.to_integral_value()):
        return False
    return version >= RECORD_VERSION


def _unreadable(item: Mapping[str, Any], field: str) -> UnreadableInstance:
    return UnreadableInstance(created_at=_creation_time(item.get("created_at")), field=field)


def _creation_time(value: object) -> str:
    """The stored creation time, or "unknown": it is logged, so any other stored text is withheld."""
    if not isinstance(value, str):
        return "unknown"
    try:
        return str(datetime.fromisoformat(value))
    except ValueError:
        return "unknown"
