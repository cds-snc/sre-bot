"""Unit tests for the incident core settings slice, the [incident_core] table.

Settings are built from the checked-in configuration files the test run installs and
from the environment with monkeypatch; nothing is stubbed. The table names default to
the provisioned tables, the new-incident policy is unset by default, both reject values
that could never work, and the Google document ids are non-public values: declared empty
in base.toml, held by no configuration file, set only from the environment.
"""

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from contracts.configuration import ConfigurationError, install_configuration_files, uninstall_configuration_files
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import IncidentCoreSettings, SecurityIncidentAI, get_incident_core_settings
from features.incident.common.vocabulary import Severity
from server.configuration.loader import CONFIG_DIR

pytestmark = pytest.mark.unit

_DOCUMENT_IDS = ("folder_id", "report_template_id", "list_sheet_id")


@dataclass(frozen=True)
class _Files:
    environment: str
    paths: tuple[Path, ...]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(IncidentCoreSettings.model_config, "env_file", None)
    get_incident_core_settings.cache_clear()
    yield
    get_incident_core_settings.cache_clear()


def test_table_names_default_to_the_provisioned_tables() -> None:
    """Defaults match the tables terraform/dynamodb.tf creates, so no environment needs to set them."""
    settings = IncidentCoreSettings()

    assert settings.incidents_table == "incidents"
    assert settings.timeline_table == "sre_bot_incident_timeline"
    assert settings.status_updates_table == "sre_bot_incident_status_updates"
    assert settings.bindings_table == "sre_bot_incident_bindings"


def test_table_names_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each table name keeps its INCIDENT_CORE__ name."""
    monkeypatch.setenv("INCIDENT_CORE__INCIDENTS_TABLE", "incidents_test")
    monkeypatch.setenv("INCIDENT_CORE__TIMELINE_TABLE", "timeline_test")
    monkeypatch.setenv("INCIDENT_CORE__STATUS_UPDATES_TABLE", "status_updates_test")
    monkeypatch.setenv("INCIDENT_CORE__BINDINGS_TABLE", "bindings_test")

    settings = IncidentCoreSettings()

    assert settings.incidents_table == "incidents_test"
    assert settings.timeline_table == "timeline_test"
    assert settings.status_updates_table == "status_updates_test"
    assert settings.bindings_table == "bindings_test"


@pytest.mark.parametrize("key", ["incidents_table", "timeline_table", "status_updates_table", "bindings_table"])
def test_a_blank_table_name_is_rejected_naming_the_key(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    """A blank name could never address a table, so the slice fails naming the key."""
    monkeypatch.setenv(f"INCIDENT_CORE__{key.upper()}", "  ")

    with pytest.raises(ConfigurationError, match=key):
        IncidentCoreSettings()


def test_the_full_read_cap_defaults_to_ten_thousand_items() -> None:
    """Far above today's 323 incidents, so a whole-table read fails only on a table that outgrew it."""
    assert IncidentCoreSettings().full_read_max_items == 10000


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_full_read_cap_below_one_is_rejected_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """A cap below one could never read a table, so the slice fails naming the key."""
    monkeypatch.setenv("INCIDENT_CORE__FULL_READ_MAX_ITEMS", value)

    with pytest.raises(ConfigurationError, match="full_read_max_items"):
        IncidentCoreSettings()


def test_the_timeline_recompute_bound_defaults_to_three_writes() -> None:
    """Three guarded writes per timeline update, each from a fresh read, the bound #1858 shipped."""
    assert IncidentCoreSettings().timeline_update_attempts == 3


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_timeline_recompute_bound_below_one_is_rejected_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """A bound below one could never write an entry, so the slice fails naming the key."""
    monkeypatch.setenv("INCIDENT_CORE__TIMELINE_UPDATE_ATTEMPTS", value)

    with pytest.raises(ConfigurationError, match="timeline_update_attempts"):
        IncidentCoreSettings()


def test_the_conversation_name_bound_defaults_to_five_candidates() -> None:
    """Five names per incident conversation, the first and then -2 to -5, as the legacy bot tried."""
    assert IncidentCoreSettings().conversation_name_attempts == 5


def test_the_conversation_name_bound_is_changed_in_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """An organisation tunes the bound without a code change."""
    monkeypatch.setenv("INCIDENT_CORE__CONVERSATION_NAME_ATTEMPTS", "8")

    assert IncidentCoreSettings().conversation_name_attempts == 8


def test_conversation_names_are_production_shaped_by_default() -> None:
    """The code default names conversations incident-; an environment file opts into incident-dev-."""
    assert IncidentCoreSettings.model_fields["dev_conversation_names"].default is False


def test_dev_conversation_names_are_set_in_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_CORE__DEV_CONVERSATION_NAMES", "true")

    assert IncidentCoreSettings().dev_conversation_names is True


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_conversation_name_bound_below_one_is_rejected_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """A bound below one would leave declare no name to try, so the slice fails at boot naming the key."""
    monkeypatch.setenv("INCIDENT_CORE__CONVERSATION_NAME_ATTEMPTS", value)

    with pytest.raises(ConfigurationError, match="conversation_name_attempts"):
        IncidentCoreSettings()


def test_every_severity_is_offered_in_order_by_default() -> None:
    """The code default and base.toml agree: the whole closed set, most severe first."""
    base = tomllib.loads((CONFIG_DIR / "base.toml").read_text(encoding="utf-8"))

    assert IncidentCoreSettings().offered_severities == tuple(Severity)
    assert IncidentCoreSettings.model_fields["offered_severities"].default == tuple(Severity)
    assert base["incident_core"]["offered_severities"] == [level.value for level in Severity]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("[1, 2, 3]", (Severity.SEV1, Severity.SEV2, Severity.SEV3)),
        ("[3, 1]", (Severity.SEV3, Severity.SEV1)),
        ("[0]", (Severity.SEV0,)),
    ],
)
def test_offered_severities_are_a_subset_in_the_configured_order(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: tuple[Severity, ...]
) -> None:
    """An organisation offers the levels it uses; a list replaces the default and never adds to it."""
    monkeypatch.setenv("INCIDENT_CORE__OFFERED_SEVERITIES", value)

    assert IncidentCoreSettings().offered_severities == expected


@pytest.mark.parametrize("value", ["[]", "[1, 1]", "[5]", "[-1]", "[true]", '["1"]', "[1.0]", "[1.5]", "3"])
def test_offered_severities_outside_the_rules_fail_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """Empty, repeated, outside the closed set or not a whole number: the slice fails at boot naming the key."""
    monkeypatch.setenv("INCIDENT_CORE__OFFERED_SEVERITIES", value)

    with pytest.raises(ConfigurationError, match="offered_severities"):
        IncidentCoreSettings()


def test_an_environment_files_offered_severities_replace_the_base_files(tmp_path: Path) -> None:
    """The deep merge of the two files replaces a list whole, so an environment can narrow it."""
    base = tmp_path / "base.toml"
    environment = tmp_path / "ci.toml"
    base.write_text("[incident_core]\noffered_severities = [0, 1, 2, 3, 4]\n")
    environment.write_text("[incident_core]\noffered_severities = [2, 1]\n")
    install_configuration_files(_Files("ci", (base, environment)))

    assert IncidentCoreSettings().offered_severities == (Severity.SEV2, Severity.SEV1)


def test_the_time_zone_defaults_to_the_one_incident_times_were_rendered_in() -> None:
    assert IncidentCoreSettings().time_zone == "America/Toronto"


def test_the_time_zone_is_changed_in_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_CORE__TIME_ZONE", "America/Vancouver")

    assert IncidentCoreSettings().time_zone == "America/Vancouver"


@pytest.mark.parametrize("value", ["", "Mars/Olympus", "../etc/passwd", "ET", "America"])
def test_a_time_zone_that_is_not_an_iana_name_fails_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """An unknown zone stops boot instead of rendering times in another one."""
    monkeypatch.setenv("INCIDENT_CORE__TIME_ZONE", value)

    with pytest.raises(ConfigurationError, match="time_zone"):
        IncidentCoreSettings()


def test_ai_on_a_security_incident_needs_a_confirmation_by_default() -> None:
    assert IncidentCoreSettings().security_incident_ai is SecurityIncidentAI.CONFIRM
    assert IncidentCoreSettings.model_fields["security_incident_ai"].default is SecurityIncidentAI.CONFIRM


def test_ai_on_a_security_incident_is_switched_off_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_CORE__SECURITY_INCIDENT_AI", "off")

    assert IncidentCoreSettings().security_incident_ai is SecurityIncidentAI.OFF


@pytest.mark.parametrize("value", ["", "Off", " off", "on", "true", "never"])
def test_any_other_ai_rule_in_the_environment_fails_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """A mistyped off must stop boot, never fall back to the default."""
    monkeypatch.setenv("INCIDENT_CORE__SECURITY_INCIDENT_AI", value)

    with pytest.raises(ConfigurationError, match="(?i)security_incident_ai"):
        IncidentCoreSettings()


@pytest.mark.parametrize(
    ("toml_value", "expected"),
    [('"off"', SecurityIncidentAI.OFF), ('"confirm"', SecurityIncidentAI.CONFIRM), ("false", None), ("0", None), ('"OFF"', None)],
)
def test_the_ai_rule_in_a_file_is_one_of_the_two_words(
    tmp_path: Path, toml_value: str, expected: SecurityIncidentAI | None
) -> None:
    """A boolean or a number is refused, not read as off."""
    base = tmp_path / "base.toml"
    environment = tmp_path / "ci.toml"
    base.write_text(f"[incident_core]\nsecurity_incident_ai = {toml_value}\n")
    environment.write_text("")
    install_configuration_files(_Files("ci", (base, environment)))

    if expected is not None:
        assert IncidentCoreSettings().security_incident_ai is expected
        return
    with pytest.raises(ConfigurationError, match="security_incident_ai"):
        IncidentCoreSettings()


def test_the_new_incident_policy_is_unset_by_default() -> None:
    """Unset resolves later to the only configured system, so most instances never set it."""
    assert IncidentCoreSettings().new_incident_system is None


@pytest.mark.parametrize(("value", "expected"), [("slack", WorkplaceSystem.SLACK), ("google", WorkplaceSystem.GOOGLE)])
def test_the_new_incident_policy_names_a_system(monkeypatch: pytest.MonkeyPatch, value: str, expected: WorkplaceSystem) -> None:
    """The policy holds a system, never a tenant id."""
    monkeypatch.setenv("INCIDENT_CORE__NEW_INCIDENT_SYSTEM", value)

    assert IncidentCoreSettings().new_incident_system is expected


def test_an_unknown_system_in_the_policy_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """The system is a closed enum, validated strictly where it is chosen."""
    monkeypatch.setenv("INCIDENT_CORE__NEW_INCIDENT_SYSTEM", "T0123ABC")

    with pytest.raises(ConfigurationError, match="INCIDENT_CORE__NEW_INCIDENT_SYSTEM"):
        IncidentCoreSettings()


def test_base_declares_the_tables_and_empty_document_ids() -> None:
    """Every default lives in base.toml; the ids are declared empty there."""
    base = tomllib.loads((CONFIG_DIR / "base.toml").read_text(encoding="utf-8"))

    assert base["incident_core"] == {
        "incidents_table": "incidents",
        "timeline_table": "sre_bot_incident_timeline",
        "status_updates_table": "sre_bot_incident_status_updates",
        "bindings_table": "sre_bot_incident_bindings",
        "members_table": "sre_bot_incident_members",
        "full_read_max_items": 10000,
        "timeline_update_attempts": 3,
        "conversation_name_attempts": 5,
        "dev_conversation_names": False,
        "offered_severities": [0, 1, 2, 3, 4],
        "time_zone": "America/Toronto",
        "security_incident_ai": "confirm",
        "folder_id": "",
        "report_template_id": "",
        "list_sheet_id": "",
    }


@pytest.mark.parametrize("environment", ["ci", "local"])
def test_no_environment_file_holds_a_table_or_a_document_id(environment: str) -> None:
    """No environment file names a table or an id: the defaults are the provisioned tables and ids come from the environment.

    The new-incident policy, the dev conversation names and the rule for AI on security incidents are the
    [incident_core] keys an environment sets: the first depends on which workplace systems that environment
    configures, the second on whether its conversations must be told apart from production's, the third on
    the organisation's approval of the model. ci.toml holds no [incident_core] table.
    """
    values = tomllib.loads((CONFIG_DIR / f"{environment}.toml").read_text(encoding="utf-8"))

    assert set(values.get("incident_core", {})) <= {
        "new_incident_system",
        "dev_conversation_names",
        "security_incident_ai",
    }
    if environment == "ci":
        assert "incident_core" not in values


@pytest.mark.parametrize("field", _DOCUMENT_IDS)
def test_a_document_id_is_empty_by_default_and_read_from_the_environment(monkeypatch: pytest.MonkeyPatch, field: str) -> None:
    """An empty id does not fail the slice; the environment supplies the value."""
    assert getattr(IncidentCoreSettings(), field) == ""

    monkeypatch.setenv(f"INCIDENT_CORE__{field.upper()}", "id-from-env")

    assert getattr(IncidentCoreSettings(), field) == "id-from-env"


def test_a_document_id_never_appears_in_the_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-public value is never logged in full, so the slice's repr leaves it out."""
    monkeypatch.setenv("INCIDENT_CORE__FOLDER_ID", "folder-secretish")

    assert "folder-secretish" not in repr(IncidentCoreSettings())


def test_an_unknown_key_in_the_table_fails_naming_it(tmp_path: Path) -> None:
    """extra=forbid: a mistyped key fails instead of being ignored."""
    base = tmp_path / "base.toml"
    environment = tmp_path / "ci.toml"
    base.write_text('[incident_core]\nincidents_tabel = "x"\n')
    environment.write_text("")
    install_configuration_files(_Files("ci", (base, environment)))

    with pytest.raises(ConfigurationError, match="incidents_tabel"):
        IncidentCoreSettings()


def test_building_before_install_raises() -> None:
    uninstall_configuration_files()

    with pytest.raises(ConfigurationError):
        IncidentCoreSettings()


def test_the_provider_returns_one_cached_instance() -> None:
    """Every caller shares the process-wide slice."""
    assert get_incident_core_settings() is get_incident_core_settings()
