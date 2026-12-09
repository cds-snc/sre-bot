"""Unit tests for the [incident_response] slice: the declare path's Slack ids, its non-public ids, its initial status, the upgrade job keys and the list rebuild keys.

Settings are built from the checked-in configuration files the test run installs (or the
real loader for one environment) and from the environment with monkeypatch; nothing is
stubbed. The Slack ids are deployment configuration: declared empty in base.toml, set in
production.toml only. The handbook id is non-public: declared empty in base.toml, held by no
environment file, read only from INCIDENT_RESPONSE__HANDBOOK_ID, and kept out of the repr. The
legacy upgrade job keys are declared in base.toml at their defaults (mode off); ci and local
keep them, so the job is unregistered there, and production dry-runs it every five minutes
for its rerun (the run procedure's dry run first). The Notify placement folder id is
non-public like the handbook id. A declared incident's initial status is a setting, declared Open
in base.toml, so an organisation changes it in configuration, never in code; only an open status
is accepted. The list rebuild keys are declared in base.toml with the mode off; no environment
file sets them yet, so every environment resolves the rebuild off at 07:00 UTC with a 600 s lease.
A value outside its range fails naming the key. An unknown key fails naming it.
"""

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from contracts.configuration import ConfigurationError, install_configuration_files, uninstall_configuration_files
from features.incident.common.vocabulary import IncidentStatus
from features.incident.response.settings import (
    IncidentResponseSettings,
    ListRebuildMode,
    UpgradeMode,
    get_incident_response_settings,
)
from server.configuration.loader import CONFIG_DIR, load_configuration_files

pytestmark = pytest.mark.unit

_FIELDS = ("handbook_id", "notify_management_placement_id")
_SLACK_IDS = ("announcement_channel_id", "security_group_id", "policy_group_id", "notify_management_group_id")
_UPGRADE_KEYS = {"upgrade_mode": "off", "upgrade_interval_minutes": 30, "upgrade_lease_ttl_seconds": 900}
_REBUILD_KEYS = {"list_rebuild_mode": "off", "list_rebuild_schedule": "07:00", "list_rebuild_lease_ttl_seconds": 600}
_DECLARE_KEYS = {"initial_status": "Open"}
_NUDGE_KEYS = {"stale_nudge_schedule": "16:00", "stale_after_days": 14, "stale_nudge_lease_ttl_seconds": 1800}
_SUMMARY_KEYS = {
    "summary_history_limit": 750,
    "summary_max_history_limit": 1000,
    "summary_default_since_hours": 24,
    "summary_max_output_tokens": 3000,
}


@dataclass(frozen=True)
class _Files:
    environment: str
    paths: tuple[Path, ...]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(IncidentResponseSettings.model_config, "env_file", None)
    for name in (
        f"INCIDENT_RESPONSE__{field.upper()}"
        for field in (*_SLACK_IDS, *_UPGRADE_KEYS, *_REBUILD_KEYS, *_DECLARE_KEYS, *_NUDGE_KEYS, *_SUMMARY_KEYS, *_FIELDS)
    ):
        monkeypatch.delenv(name, raising=False)
    get_incident_response_settings.cache_clear()
    yield
    get_incident_response_settings.cache_clear()


def test_base_declares_every_id_empty_and_the_upgrade_keys_at_their_defaults() -> None:
    base = tomllib.loads((CONFIG_DIR / "base.toml").read_text(encoding="utf-8"))

    assert base["incident_response"] == {
        **dict.fromkeys((*_SLACK_IDS, *_FIELDS), ""),
        **_DECLARE_KEYS,
        **_NUDGE_KEYS,
        **_SUMMARY_KEYS,
        **_UPGRADE_KEYS,
        **_REBUILD_KEYS,
    }
    assert "incident" not in base


@pytest.mark.parametrize("environment", ["ci", "local"])
def test_ci_and_local_leave_the_upgrade_job_off(environment: str) -> None:
    """Each environment's real loader resolves the mode off with the base interval and lease.

    Only an environment's run procedure sets another mode in its file; the assertion is on the
    resolved slice, not on the file text.
    """
    install_configuration_files(load_configuration_files(environment))

    settings = IncidentResponseSettings()

    assert (settings.upgrade_mode, settings.upgrade_interval_minutes, settings.upgrade_lease_ttl_seconds) == (
        UpgradeMode.OFF,
        30,
        900,
    )


def test_production_dry_runs_the_upgrade_job_every_five_minutes() -> None:
    """Production's real loader resolves a dry run on a five-minute interval with the base lease.

    The short interval lets a report be read soon after a deploy restarts the first-run wait.
    """
    install_configuration_files(load_configuration_files("production"))

    settings = IncidentResponseSettings()

    assert (settings.upgrade_mode, settings.upgrade_interval_minutes, settings.upgrade_lease_ttl_seconds) == (
        UpgradeMode.DRY_RUN,
        5,
        900,
    )


@pytest.mark.parametrize("environment", ["ci", "local", "production"])
def test_every_environment_resolves_the_list_rebuild_off(environment: str) -> None:
    """No environment file sets the rebuild keys yet; the resolved slice carries the base values."""
    install_configuration_files(load_configuration_files(environment))

    settings = IncidentResponseSettings()

    assert (settings.list_rebuild_mode, settings.list_rebuild_schedule, settings.list_rebuild_lease_ttl_seconds) == (
        ListRebuildMode.OFF,
        "07:00",
        600,
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("list_rebuild_mode", "always"),
        ("list_rebuild_schedule", "7:00"),
        ("list_rebuild_schedule", "24:00"),
        ("list_rebuild_lease_ttl_seconds", "0"),
    ],
)
def test_a_list_rebuild_key_out_of_range_fails_naming_it(monkeypatch: pytest.MonkeyPatch, key: str, value: str) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv(f"INCIDENT_RESPONSE__{key.upper()}", value)

    with pytest.raises(ConfigurationError, match=key):
        IncidentResponseSettings()


@pytest.mark.parametrize("mode", ["dry_run", "apply"])
def test_the_upgrade_mode_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv("INCIDENT_RESPONSE__UPGRADE_MODE", mode)

    assert IncidentResponseSettings().upgrade_mode is UpgradeMode(mode)


@pytest.mark.parametrize(
    ("key", "value"),
    [("upgrade_mode", "nonsense"), ("upgrade_interval_minutes", "0"), ("upgrade_lease_ttl_seconds", "0")],
)
def test_an_upgrade_key_out_of_range_fails_naming_it(monkeypatch: pytest.MonkeyPatch, key: str, value: str) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv(f"INCIDENT_RESPONSE__{key.upper()}", value)

    with pytest.raises(ConfigurationError, match=key):
        IncidentResponseSettings()


def test_the_smallest_interval_and_lease_are_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv("INCIDENT_RESPONSE__UPGRADE_INTERVAL_MINUTES", "1")
    monkeypatch.setenv("INCIDENT_RESPONSE__UPGRADE_LEASE_TTL_SECONDS", "1")

    settings = IncidentResponseSettings()

    assert (settings.upgrade_interval_minutes, settings.upgrade_lease_ttl_seconds) == (1, 1)


@pytest.mark.parametrize("environment", ["ci", "local", "production"])
def test_no_environment_file_holds_a_non_public_id(environment: str) -> None:
    values = tomllib.loads((CONFIG_DIR / f"{environment}.toml").read_text(encoding="utf-8"))

    assert not set(values.get("incident_response", {})) & set(_FIELDS)
    assert "incident" not in values


def test_production_resolves_the_slack_ids_production_ran_on() -> None:
    """production.toml holds the production workspace's announcement channel and user group ids."""
    install_configuration_files(load_configuration_files("production"))

    settings = IncidentResponseSettings()

    assert (
        settings.announcement_channel_id,
        settings.security_group_id,
        settings.policy_group_id,
        settings.notify_management_group_id,
    ) == (
        "CUYR73ESX",
        "S057X3XB5FX",
        "S0CHP1YRQNQ",
        "S0BC6L00PUG",
    )


@pytest.mark.parametrize("environment", ["local", "ci"])
def test_local_and_ci_configure_no_slack_id(environment: str) -> None:
    """Local shares the production workspace, so no production id is a default where developers run the bot."""
    install_configuration_files(load_configuration_files(environment))

    settings = IncidentResponseSettings()

    assert [getattr(settings, field) for field in _SLACK_IDS] == ["", "", "", ""]


def test_a_prefixed_environment_variable_beats_the_files(monkeypatch: pytest.MonkeyPatch) -> None:
    install_configuration_files(load_configuration_files("production"))
    monkeypatch.setenv("INCIDENT_RESPONSE__ANNOUNCEMENT_CHANNEL_ID", "C0OVERRIDE")

    assert IncidentResponseSettings().announcement_channel_id == "C0OVERRIDE"


def test_the_legacy_table_fails_the_slice_naming_it(tmp_path: Path) -> None:
    """A file still holding an [incident] key under [incident_response] is an unknown key, not a silent drop."""
    base = tmp_path / "base.toml"
    environment = tmp_path / "ci.toml"
    base.write_text('[incident_response]\nincident_channel = "C0OLD"\n')
    environment.write_text("")
    install_configuration_files(_Files("ci", (base, environment)))

    with pytest.raises(ConfigurationError, match="incident_channel"):
        IncidentResponseSettings()


@pytest.mark.parametrize("field", _FIELDS)
def test_an_id_is_empty_by_default_and_read_from_the_environment(monkeypatch: pytest.MonkeyPatch, field: str) -> None:
    """An empty id does not fail the slice; the legacy reader fails at first use instead."""
    assert getattr(IncidentResponseSettings(), field) == ""

    monkeypatch.setenv(f"INCIDENT_RESPONSE__{field.upper()}", "id-from-env")

    assert getattr(IncidentResponseSettings(), field) == "id-from-env"


def test_an_id_never_appears_in_the_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in _FIELDS:
        monkeypatch.setenv(f"INCIDENT_RESPONSE__{field.upper()}", f"value-of-{field}")

    rendered = repr(IncidentResponseSettings())

    assert not [field for field in _FIELDS if f"value-of-{field}" in rendered]


def test_an_unknown_key_in_the_table_fails_naming_it(tmp_path: Path) -> None:
    base = tmp_path / "base.toml"
    environment = tmp_path / "ci.toml"
    base.write_text('[incident_response]\nunknown_id = "x"\n')
    environment.write_text("")
    install_configuration_files(_Files("ci", (base, environment)))

    with pytest.raises(ConfigurationError, match="unknown_id"):
        IncidentResponseSettings()


def test_building_before_install_raises() -> None:
    uninstall_configuration_files()

    with pytest.raises(ConfigurationError):
        IncidentResponseSettings()


def test_the_provider_returns_one_cached_instance() -> None:
    assert get_incident_response_settings() is get_incident_response_settings()


def test_a_declared_incident_opens_as_open_by_default() -> None:
    assert IncidentResponseSettings().initial_status is IncidentStatus.OPEN


def test_the_initial_status_is_changed_in_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_RESPONSE__INITIAL_STATUS", "In Progress")

    assert IncidentResponseSettings().initial_status is IncidentStatus.IN_PROGRESS


@pytest.mark.parametrize("value", ["Closed", "Reviewed", "Ready to be Reviewed", "Triage"])
def test_an_initial_status_that_is_not_open_fails_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("INCIDENT_RESPONSE__INITIAL_STATUS", value)

    with pytest.raises(ConfigurationError, match="initial_status"):
        IncidentResponseSettings()


@pytest.mark.parametrize(
    ("key", "value"),
    [("stale_nudge_schedule", "24:00"), ("stale_nudge_schedule", "9:00"), ("stale_after_days", "0")],
)
def test_a_nudge_value_outside_its_range_fails_naming_the_key(monkeypatch: pytest.MonkeyPatch, key: str, value: str) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv(f"INCIDENT_RESPONSE__{key.upper()}", value)

    with pytest.raises(ConfigurationError, match=key):
        get_incident_response_settings()


def test_the_summary_bounds_and_budget_default_to_what_summarize_ran_with() -> None:
    install_configuration_files(load_configuration_files("production"))
    settings = get_incident_response_settings()

    assert {key: getattr(settings, key) for key in _SUMMARY_KEYS} == _SUMMARY_KEYS


@pytest.mark.parametrize("key", _SUMMARY_KEYS)
def test_a_summary_value_is_changed_in_configuration(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv(f"INCIDENT_RESPONSE__{key.upper()}", "7")

    assert getattr(get_incident_response_settings(), key) == 7


@pytest.mark.parametrize("key", _SUMMARY_KEYS)
def test_a_summary_value_below_one_fails_naming_the_key(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    install_configuration_files(load_configuration_files("ci"))
    monkeypatch.setenv(f"INCIDENT_RESPONSE__{key.upper()}", "0")

    with pytest.raises(ConfigurationError, match=key):
        get_incident_response_settings()
