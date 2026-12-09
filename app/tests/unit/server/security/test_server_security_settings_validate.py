"""The [authorization] slice refuses a role that would be ambiguous or grant a malformed id.

Each case builds AuthorizationSettings from keyword values (no configuration file),
so a refusal is the ConfigurationError naming the table, key and reason; base.toml's empty
roles table must give no role.
"""

from typing import Any

import pytest

from contracts.configuration import ConfigurationError, install_configuration_files
from server.configuration.loader import load_configuration_files
from server.security.settings import AuthorizationSettings, RoleEntry

pytestmark = pytest.mark.unit

GROUP = {"idp": "google", "tenant": "C-test", "group_id": "g-operators", "label": "Operators"}
PRINCIPAL = {"issuer": "https://ci.test.invalid", "subject": "repo:example/deploy", "label": "Deploy"}


def _role(**overrides: Any) -> dict[str, Any]:
    return {"permissions": ["webhooks.admin"], "groups": [GROUP], "machine_principals": [PRINCIPAL]} | overrides


def test_a_role_maps_permissions_to_group_and_machine_principal_references() -> None:
    settings = AuthorizationSettings(roles={"operators": _role()})

    role = settings.roles["operators"]
    assert role.permissions == ("webhooks.admin",)
    assert role.groups[0].reference().group_id == "g-operators"
    assert role.machine_principals[0].subject == "repo:example/deploy"


@pytest.mark.parametrize(
    ("roles", "message"),
    [
        ({"Operators": _role()}, "role name"),
        ({"operators": _role(permissions=[])}, "at least 1"),
        ({"operators": _role(permissions=["webhooks:admin"])}, "not a permission id"),
        ({"operators": _role(permissions=["webhooks.admin", "webhooks.admin"])}, "more than once"),
        ({"operators": _role(groups=[GROUP, GROUP | {"label": "Again"}])}, "group more than once"),
        ({"operators": _role(machine_principals=[PRINCIPAL, PRINCIPAL])}, "principal more than once"),
        ({"operators": _role(groups=[GROUP | {"label": ""}])}, "at least 1 character"),
        ({"operators": _role(groups=[GROUP | {"idp": "entra"}])}, "idp"),
        ({"operators": _role(scopes=["x"])}, "Extra inputs"),
    ],
)
def test_an_invalid_role_is_refused(roles: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        AuthorizationSettings(roles=roles)


def test_the_base_file_configures_no_role() -> None:
    install_configuration_files(load_configuration_files("ci"))

    assert AuthorizationSettings().roles == {}
    assert RoleEntry.model_fields["groups"].default == ()


def test_the_decision_lifetimes_default_to_the_adr_values() -> None:
    install_configuration_files(load_configuration_files("ci"))

    settings = AuthorizationSettings()

    assert (
        settings.decision_lifetime_seconds,
        settings.denied_lifetime_seconds,
        settings.outage_grace_seconds,
        settings.verdict_cache_max_entries,
    ) == (900, 60, 900, 10000)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("decision_lifetime_seconds", 299),
        ("decision_lifetime_seconds", 3601),
        ("denied_lifetime_seconds", 0),
        ("denied_lifetime_seconds", 301),
        ("outage_grace_seconds", -1),
        ("outage_grace_seconds", 901),
        ("verdict_cache_max_entries", 0),
    ],
)
def test_a_lifetime_outside_its_bounds_is_refused(key: str, value: int) -> None:
    with pytest.raises(ConfigurationError, match=key):
        AuthorizationSettings(**{key: value})
