"""The incident-role check: who on the record may make a change limited to some incident roles.

``check_incident_role`` reads the record only. A person holding one of the allowed roles
is allowed, and the result names that role (the first in the roles' declared order when
they hold several). When nobody holds any allowed role, the person who declared the
incident is allowed and the result carries no role. Everyone else is refused with
``INCIDENT_ROLE_REQUIRED``, logged once as ``incident_role_refused``. No stub is needed:
incidents are built from the shared factory with the roles each case sets, and the log
is read through structlog's capture.
"""

from dataclasses import replace

import pytest
from structlog.testing import capture_logs

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import Incident, check_incident_role
from tests.factories.incident import declared_incident

pytestmark = pytest.mark.unit

DECLARER = "U0DECLARER"
HOLDER = "U0HOLDER"
OTHER = "U0OTHER"
MEETING_ROLES = (IncidentRole.INCIDENT_COMMANDER, IncidentRole.OPERATIONS_LEAD, IncidentRole.POSTMORTEM_OWNER)


def incident_with(**roles: str) -> Incident:
    """A declared incident (declarer U0DECLARER) holding only the given roles."""
    return replace(declared_incident("inc-1"), **roles)


@pytest.mark.parametrize("role", MEETING_ROLES)
def test_a_holder_of_an_allowed_role_is_allowed_and_named(role: IncidentRole) -> None:
    result = check_incident_role(incident_with(**{role.value: HOLDER}), HOLDER, MEETING_ROLES)

    assert result.is_success
    assert result.data is role


def test_a_holder_of_two_allowed_roles_is_named_by_the_first_in_role_order() -> None:
    incident = incident_with(postmortem_owner=HOLDER, operations_lead=HOLDER)

    result = check_incident_role(incident, HOLDER, (IncidentRole.POSTMORTEM_OWNER, IncidentRole.OPERATIONS_LEAD))

    assert result.data is IncidentRole.OPERATIONS_LEAD


def test_the_declarer_is_allowed_without_a_role_when_nobody_holds_an_allowed_one() -> None:
    incident = incident_with(communications_lead=OTHER)

    result = check_incident_role(incident, DECLARER, MEETING_ROLES)

    assert result.is_success
    assert result.data is None


def test_the_declarer_is_refused_once_another_person_holds_an_allowed_role() -> None:
    result = check_incident_role(incident_with(incident_commander=OTHER), DECLARER, MEETING_ROLES)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED


def test_a_member_holding_no_role_is_refused_and_the_refusal_logged_once() -> None:
    incident = incident_with(incident_commander=HOLDER)

    with capture_logs() as logs:
        result = check_incident_role(incident, OTHER, MEETING_ROLES)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    refusals = [entry for entry in logs if entry["event"] == "incident_role_refused"]
    assert refusals == [
        {
            "event": "incident_role_refused",
            "log_level": "info",
            "incident_id": "inc-1",
            "user_id": OTHER,
            "roles": ["incident_commander", "operations_lead", "postmortem_owner"],
        }
    ]


def test_a_holder_of_a_role_outside_the_allowed_ones_is_refused() -> None:
    incident = incident_with(incident_commander=HOLDER, communications_lead=OTHER)

    result = check_incident_role(incident, OTHER, MEETING_ROLES)

    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED


def test_on_an_incident_with_no_role_anyone_but_the_declarer_is_refused() -> None:
    result = check_incident_role(incident_with(), OTHER, MEETING_ROLES)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED


def test_an_empty_set_of_allowed_roles_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="roles"):
        check_incident_role(incident_with(), DECLARER, ())
