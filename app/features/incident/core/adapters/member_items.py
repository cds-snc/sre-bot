"""Write an ``IncidentMember`` as a members-table item, and read it back.

Pure: no store and no I/O. An item sits under its incident (partition ``PK``) at the person id
(sort ``SK``), matching terraform/dynamodb.tf. The item holds the person id, never a platform user
id or an email (decisions/people-and-accounts.md).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from features.incident.core.domain import IncidentMember, MemberSource

PARTITION_ATTRIBUTE = "PK"
SORT_ATTRIBUTE = "SK"
_SOURCE = "source"
_ADDED_BY = "added_by"
_ADDED_AT = "added_at"


class UnreadableMemberItemError(ValueError):
    """A stored member item that does not hold a member."""


def member_item(member: IncidentMember) -> dict[str, Any]:
    """The stored item of ``member``."""
    return {
        PARTITION_ATTRIBUTE: member.incident_id,
        SORT_ATTRIBUTE: member.person_id,
        _SOURCE: member.source.value,
        _ADDED_BY: member.added_by,
        _ADDED_AT: member.added_at.isoformat(),
    }


def parse_member_item(item: Mapping[str, Any]) -> IncidentMember:
    """The member a stored item holds.

    Raises:
        UnreadableMemberItemError: An attribute is missing or holds no valid value.
    """
    try:
        return IncidentMember(
            incident_id=str(item[PARTITION_ATTRIBUTE]),
            person_id=str(item[SORT_ATTRIBUTE]),
            source=MemberSource(item[_SOURCE]),
            added_by=str(item[_ADDED_BY]),
            added_at=datetime.fromisoformat(item[_ADDED_AT]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise UnreadableMemberItemError(str(exc)) from exc
