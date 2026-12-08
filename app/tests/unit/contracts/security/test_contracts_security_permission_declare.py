"""A Permission accepts only an id in the dotted grammar and defaults to a non-privileged write.

Pure value tests: each malformed id must be refused at construction, so a plugin
cannot declare one, and the defaults must fail closed (write, not read).
"""

import pytest

from contracts.security import Permission, PermissionAction, PermissionLevel, is_permission_id
from contracts.security.permissions import PERMISSION_ID_MAX_LENGTH

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("permission_id", ["webhooks.admin", "incident.playbook.manage", "access.audit_log.read"])
def test_a_dotted_lowercase_id_is_accepted(permission_id: str) -> None:
    assert Permission(permission_id, PermissionLevel.ROLE).id == permission_id


@pytest.mark.parametrize(
    "permission_id",
    ["webhooks", "webhooks:admin", "Webhooks.admin", "webhooks..admin", "webhooks.admin.", "1webhooks.admin", "webhooks.2nd", ""],
)
def test_a_malformed_id_is_refused(permission_id: str) -> None:
    with pytest.raises(ValueError, match="permission id"):
        Permission(permission_id, PermissionLevel.ROLE)


def test_an_id_longer_than_the_limit_is_refused() -> None:
    at_limit = "webhooks." + "a" * (PERMISSION_ID_MAX_LENGTH - len("webhooks."))

    assert is_permission_id(at_limit)
    assert not is_permission_id(at_limit + "a")


def test_a_permission_defaults_to_a_non_privileged_write_in_its_first_segment() -> None:
    permission = Permission("incident.declare", PermissionLevel.AUTHENTICATED)

    assert permission.action is PermissionAction.WRITE
    assert permission.privileged is False
    assert permission.root == "incident"
