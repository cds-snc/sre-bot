"""Unit tests for loading the GitHub vendor slice from the [github] table.

Each test installs a base and a local file from tmp_path (``install_github_files``) with every
GitHub variable removed and the .env file disabled (the autouse isolation fixture), so it
observes only the values it writes and sets. The timeout comes from [github], the app and its
organisations from the optional [github.tenant] entry, and the private key only from
GITHUB__PRIVATE_KEY.
"""

from pathlib import Path

import pytest

from contracts.configuration import ConfigurationSlice
from integrations.github.settings import GitHubSettings, get_github_settings
from tests.unit.integrations.github.conftest import (
    API_URL,
    APP_ID,
    ORGANIZATIONS,
    TENANT,
    install_github_files,
    private_key_pem,
)

pytestmark = pytest.mark.unit


def test_github_settings_is_a_slice_on_the_github_table() -> None:
    """The slice reads [github] with the GITHUB__ prefix and rejects unknown keys."""
    config = GitHubSettings.model_config

    assert issubclass(GitHubSettings, ConfigurationSlice)
    assert config.get("toml_table_header") == ("github",)
    assert config.get("env_prefix") == "GITHUB__"
    assert config.get("extra") == "forbid"


@pytest.mark.parametrize("field", list(GitHubSettings.model_fields))
def test_github_settings_fields_have_no_alias(field: str) -> None:
    """Every field is read only under its GITHUB__<FIELD> name or file key: no alias widens it."""
    info = GitHubSettings.model_fields[field]

    assert (info.alias, info.validation_alias) == (None, None)


def test_the_timeout_and_connect_retries_come_from_the_github_table(tmp_path: Path) -> None:
    install_github_files(tmp_path, base="[github]\ntimeout_seconds = 7.5\nconnect_retries = 4\n")

    settings = GitHubSettings()

    assert (settings.timeout_seconds, settings.connect_retries) == (7.5, 4)


def test_nothing_set_is_github_not_configured(tmp_path: Path) -> None:
    install_github_files(tmp_path)

    settings = GitHubSettings()

    assert settings.tenant is None
    assert settings.private_key.get_secret_value() == ""
    assert (settings.timeout_seconds, settings.connect_retries) == (30.0, 2)


def test_the_tenant_entry_and_the_key_configure_github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path, environment=TENANT)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    settings = GitHubSettings()

    assert settings.tenant is not None
    assert (settings.tenant.app_id, settings.tenant.organizations, settings.tenant.api_url) == (
        APP_ID,
        ORGANIZATIONS,
        API_URL,
    )


def test_the_api_url_defaults_to_github_com(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path, environment='[github.tenant]\napp_id = 1\norganizations = ["cds-snc"]\n')
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    settings = GitHubSettings()

    assert settings.tenant is not None
    assert settings.tenant.api_url == "https://api.github.com"


def test_a_configured_organisation_is_found_case_insensitively(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path, environment=TENANT)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    tenant = GitHubSettings().tenant

    assert tenant is not None
    assert tenant.organization("CDS-SNC-Sandbox") == "cds-snc-sandbox"
    assert tenant.organization("other-org") is None


def test_the_key_never_appears_in_repr_str_or_dump(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path, environment=TENANT)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())
    body_line = private_key_pem().splitlines()[5]

    settings = GitHubSettings()

    for rendered in (repr(settings), str(settings), repr(settings.model_dump())):
        assert body_line not in rendered


def test_get_github_settings_is_cached(tmp_path: Path) -> None:
    install_github_files(tmp_path)

    assert get_github_settings() is get_github_settings()
