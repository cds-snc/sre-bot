"""Unit tests for the permission the oncall plugin declares.

Calls the hookimpl directly; no plugin manager is needed to read what it returns.
"""

import pytest

from capabilities.oncall import plugin
from contracts.security import Permission, PermissionAction, PermissionLevel

pytestmark = pytest.mark.unit


def test_the_plugin_declares_rotation_manage_as_an_unprivileged_role_write() -> None:
    """Rotation admins swap any shift and record anyone's time off; members act on their own without it."""
    assert plugin.register_permissions() == [
        Permission("oncall.rotation.manage", PermissionLevel.ROLE, PermissionAction.WRITE, privileged=False)
    ]
