"""Who may see an incident: the visibility policy every read path calls.

Pure-function tests over hand-built incidents and viewers, no stubs. Every combination of the two
permissions and the security flag is asserted, so a viewer gets nothing that is not listed here.
"""

import pytest

from features.incident.core.api import IncidentViewer, can_view, is_restricted
from tests.factories.incident import declared_incident

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("may_read", "may_read_restricted", "security_incident", "seen"),
    [
        (True, False, False, True),
        (True, True, False, True),
        (True, True, True, True),
        (True, False, True, False),
        (False, False, False, False),
        (False, False, True, False),
        (False, True, False, False),
        (False, True, True, False),
    ],
)
def test_a_viewer_sees_an_incident_only_with_the_permissions_it_needs(
    may_read: bool, may_read_restricted: bool, security_incident: bool, seen: bool
) -> None:
    viewer = IncidentViewer(may_read=may_read, may_read_restricted=may_read_restricted)

    assert can_view(declared_incident("i-1", security_incident=security_incident), viewer) is seen


def test_a_viewer_is_granted_nothing_by_default() -> None:
    assert can_view(declared_incident("i-1"), IncidentViewer()) is False


@pytest.mark.parametrize("security_incident", [True, False])
def test_a_security_incident_is_restricted(security_incident: bool) -> None:
    assert is_restricted(declared_incident("i-1", security_incident=security_incident)) is security_incident
