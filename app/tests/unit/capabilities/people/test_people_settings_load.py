"""Unit tests for loading the people slice from the [people] table.

Each test installs a base and a local file from tmp_path with every PEOPLE variable removed and
the .env file disabled, so it observes only the values it writes. The table name defaults to the
provisioned table and the merge-hop bound is checked at load.
"""

import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from capabilities.people.settings import ImportMode, LinkNoticeMode, PeopleSettings, get_people_settings
from contracts.configuration import ConfigurationError, install_configuration_files
from server.configuration.loader import TomlConfigurationFiles

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _people_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove PEOPLE variables, disable the .env file and clear the cached provider."""
    monkeypatch.setitem(PeopleSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.upper().startswith("PEOPLE_"):
            monkeypatch.delenv(key, raising=False)
    get_people_settings.cache_clear()
    yield
    get_people_settings.cache_clear()


def _install(tmp_path: Path, base: str = "[people]\n") -> None:
    (tmp_path / "base.toml").write_text(base, encoding="utf-8")
    (tmp_path / "local.toml").write_text("", encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )


def test_defaults_name_the_provisioned_table_and_follow_five_merges(tmp_path: Path) -> None:
    """Without keys, the table is the one terraform provisions and a lookup follows up to five tombstones."""
    _install(tmp_path)

    settings = PeopleSettings()

    assert settings.table_name == "sre_bot_people"
    assert settings.max_merge_hops == 5


@pytest.mark.parametrize("hops", [0, 21])
def test_a_merge_hop_bound_outside_one_to_twenty_is_refused(tmp_path: Path, hops: int) -> None:
    """The bound is at least one tombstone and at most twenty."""
    _install(tmp_path, f"[people]\nmax_merge_hops = {hops}\n")

    with pytest.raises(ConfigurationError):
        PeopleSettings()


def test_the_google_import_is_off_hourly_with_a_fifteen_minute_lease_by_default(tmp_path: Path) -> None:
    """Without keys the import registers nothing; switched on, it runs hourly, guards 25 deactivations and 20000 identities."""
    _install(tmp_path)

    settings = PeopleSettings()

    assert settings.google_import_mode is ImportMode.OFF
    assert settings.google_import_interval_minutes == 60
    assert settings.google_import_lease_ttl_seconds == 900
    assert settings.google_import_max_deactivations == 25
    assert settings.google_import_max_identities == 20000
    assert settings.google_non_human_groups == ()


@pytest.mark.parametrize("mode", ["dry_run", "apply"])
def test_the_import_mode_is_read_from_the_file(tmp_path: Path, mode: str) -> None:
    _install(tmp_path, f'[people]\ngoogle_import_mode = "{mode}"\n')

    assert PeopleSettings().google_import_mode is ImportMode(mode)


@pytest.mark.parametrize(
    "line",
    ['google_import_mode = "on"', "google_import_interval_minutes = 14", "google_import_max_deactivations = -1"],
)
def test_an_unknown_mode_a_short_interval_or_a_negative_guard_is_refused(tmp_path: Path, line: str) -> None:
    _install(tmp_path, f"[people]\n{line}\n")

    with pytest.raises(ConfigurationError):
        PeopleSettings()


def test_non_human_groups_come_from_the_environment_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Group ids are opaque provider ids kept out of the repository, so a file holding them is refused."""
    _install(tmp_path)
    monkeypatch.setenv("PEOPLE__GOOGLE_NON_HUMAN_GROUPS", '["03abc", " 04def ", "03abc"]')

    assert PeopleSettings().google_non_human_groups == ("03abc", "04def")

    monkeypatch.delenv("PEOPLE__GOOGLE_NON_HUMAN_GROUPS")
    _install(tmp_path, '[people]\ngoogle_non_human_groups = ["03abc"]\n')
    with pytest.raises(ConfigurationError):
        PeopleSettings()


@pytest.mark.parametrize("entry", ["bots@example.test", "03 abc", ""])
def test_a_non_human_group_is_a_bare_group_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    _install(tmp_path)
    monkeypatch.setenv("PEOPLE__GOOGLE_NON_HUMAN_GROUPS", f'["{entry}"]')

    with pytest.raises(ConfigurationError):
        PeopleSettings()


def test_the_slack_import_is_off_hourly_with_no_sso_email_source_by_default(tmp_path: Path) -> None:
    """Without keys the Slack import registers nothing and links nobody; sources are re-confirmed yearly."""
    _install(tmp_path)

    settings = PeopleSettings()

    assert settings.slack_import_mode is ImportMode.OFF
    assert settings.slack_import_interval_minutes == 60
    assert settings.slack_import_lease_ttl_seconds == 900
    assert settings.slack_import_max_deactivations == 25
    assert settings.slack_import_max_accounts == 20000
    assert settings.sso_email_sources == ()
    assert settings.sso_email_reconfirm_days == 365


SOURCE_TABLE = """[people]
[[people.sso_email_sources]]
platform = "slack"
tenant = "T0001"
idp = "google"
allowed_domains = ["Example.test", "example.org"]
confirmed_on = 2026-12-01
"""


def test_an_sso_email_source_is_read_from_an_array_of_tables_with_its_date(tmp_path: Path) -> None:
    _install(tmp_path, SOURCE_TABLE)

    (source,) = PeopleSettings().sso_email_sources

    assert (source.platform.value, source.tenant, source.idp.value) == ("slack", "T0001", "google")
    assert source.allowed_domains == ("example.test", "example.org")
    assert source.confirmed_on == date(2026, 12, 1)


@pytest.mark.parametrize(
    "table",
    [
        SOURCE_TABLE.replace("confirmed_on = 2026-12-01\n", ""),
        SOURCE_TABLE.replace('["Example.test", "example.org"]', "[]"),
        SOURCE_TABLE.replace('"Example.test"', '"ada@example.test"'),
        SOURCE_TABLE.replace('platform = "slack"', 'platform = "irc"'),
        SOURCE_TABLE + 'confirmed_by = "someone"\n',
        SOURCE_TABLE + SOURCE_TABLE.removeprefix("[people]\n"),
    ],
    ids=["no_date", "no_domain", "address_not_domain", "unknown_platform", "unknown_key", "duplicate"],
)
def test_an_sso_email_source_without_a_date_or_domains_or_twice_is_refused(tmp_path: Path, table: str) -> None:
    _install(tmp_path, table)

    with pytest.raises(ConfigurationError):
        PeopleSettings()


SECRET = "a-test-email-key-secret-of-32-chars!"


def test_the_email_key_secret_is_unset_by_default(tmp_path: Path) -> None:
    """No secret means no email key: the imports fail their runs and no caller links by email."""
    _install(tmp_path)

    assert PeopleSettings().email_key_secret is None


def test_the_email_key_secret_comes_from_the_environment_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The secret is read from PEOPLE__EMAIL_KEY_SECRET and never shown in the settings' repr."""
    _install(tmp_path)
    monkeypatch.setenv("PEOPLE__EMAIL_KEY_SECRET", SECRET)

    settings = PeopleSettings()

    assert settings.email_key_secret is not None
    assert settings.email_key_secret.get_secret_value() == SECRET
    assert SECRET not in repr(settings)


def test_the_terraform_placeholder_counts_as_no_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The parameter terraform creates holds a placeholder until SRE sets the value, so boot goes on without a secret."""
    _install(tmp_path)
    monkeypatch.setenv("PEOPLE__EMAIL_KEY_SECRET", "set-outside-terraform")

    assert PeopleSettings().email_key_secret is None


def test_a_secret_shorter_than_32_characters_is_refused_at_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A real but short secret is a mistake worth stopping boot for."""
    _install(tmp_path)
    monkeypatch.setenv("PEOPLE__EMAIL_KEY_SECRET", "too-short")

    with pytest.raises(ConfigurationError):
        PeopleSettings()


def test_the_backstage_caller_link_is_off_and_retries_an_unmatched_account_after_a_minute(tmp_path: Path) -> None:
    """Off by default; an unmatched account is decided again after 60 seconds, at most 10000 kept in memory."""
    _install(tmp_path)

    settings = PeopleSettings()

    assert settings.backstage_link_mode is ImportMode.OFF
    assert settings.caller_link_retry_seconds == 60
    assert settings.caller_link_retry_max_entries == 10000


@pytest.mark.parametrize(
    "line",
    ['backstage_link_mode = "on"', "caller_link_retry_seconds = 0", "caller_link_retry_max_entries = 0"],
)
def test_an_unknown_link_mode_or_a_retry_bound_below_one_is_refused(tmp_path: Path, line: str) -> None:
    _install(tmp_path, f"[people]\n{line}\n")

    with pytest.raises(ConfigurationError):
        PeopleSettings()


def test_the_link_notice_is_off_every_five_minutes_with_a_four_minute_lease_and_fifty_a_run(tmp_path: Path) -> None:
    _install(tmp_path)

    settings = PeopleSettings()

    assert settings.link_notice_mode is LinkNoticeMode.OFF
    assert (settings.link_notice_interval_seconds, settings.link_notice_lease_ttl_seconds) == (300, 240)
    assert settings.link_notice_max_per_run == 50
    assert settings.link_notice_contact_channel == ""


NOTICE_ON = 'link_notice_mode = "apply"\nlink_notice_contact_channel = "C0CONTACT"\n'


@pytest.mark.parametrize("mode", ["slack_import_mode", "backstage_link_mode"])
def test_a_link_writing_mode_is_refused_while_the_link_notice_is_off(tmp_path: Path, mode: str) -> None:
    _install(tmp_path, f'[people]\n{mode} = "apply"\n')

    with pytest.raises(ConfigurationError, match="link_notice_mode"):
        PeopleSettings()


@pytest.mark.parametrize("mode", ["slack_import_mode", "backstage_link_mode"])
def test_a_link_writing_mode_loads_once_the_link_notice_is_on(tmp_path: Path, mode: str) -> None:
    _install(tmp_path, f'[people]\n{mode} = "apply"\n{NOTICE_ON}')

    settings = PeopleSettings()

    assert settings.link_notice_mode is LinkNoticeMode.APPLY and settings.link_notice_contact_channel == "C0CONTACT"


@pytest.mark.parametrize(
    "lines",
    [
        'link_notice_mode = "apply"\n',
        'link_notice_mode = "apply"\nlink_notice_contact_channel = "#sre help"\n',
        'link_notice_mode = "dry_run"\n',
        f"{NOTICE_ON}link_notice_lease_ttl_seconds = 300\n",
        f"{NOTICE_ON}link_notice_interval_seconds = 59\n",
        f"{NOTICE_ON}link_notice_max_per_run = 0\n",
        f"{NOTICE_ON}link_notice_max_per_run = 501\n",
    ],
)
def test_an_apply_without_a_contact_channel_a_lease_not_under_the_interval_or_a_bad_bound_is_refused(
    tmp_path: Path, lines: str
) -> None:
    _install(tmp_path, f"[people]\n{lines}")

    with pytest.raises(ConfigurationError):
        PeopleSettings()
