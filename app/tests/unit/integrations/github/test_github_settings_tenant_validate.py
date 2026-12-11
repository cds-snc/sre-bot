"""Unit tests for the GitHub tenant entry's boot rules.

Each test installs files from tmp_path with every GitHub variable removed (the autouse isolation
fixture) and builds the slice directly. GitHub is never half configured: an entry needs the key
and the key needs an entry, an empty key counts as unset, and the key is a PEM. The entry lists
at least one organisation, each a valid GitHub login listed once, and the API is https. Each
failure names the key at fault, and no failure text carries the private key.
"""

from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from contracts.configuration import ConfigurationError
from integrations.github.settings import GitHubSettings
from tests.unit.integrations.github.conftest import TENANT, install_github_files, private_key_pem, public_key_pem

pytestmark = pytest.mark.unit


def _entry(organizations: str = '["cds-snc"]', extra: str = "") -> str:
    return f"[github.tenant]\napp_id = 1\norganizations = {organizations}\n{extra}"


@pytest.mark.parametrize("key", [None, ""])
def test_a_tenant_without_the_key_fails_naming_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str | None) -> None:
    install_github_files(tmp_path, environment=TENANT)
    if key is not None:
        monkeypatch.setenv("GITHUB__PRIVATE_KEY", key)

    with pytest.raises(ConfigurationError, match="GITHUB__PRIVATE_KEY"):
        GitHubSettings()


def test_the_key_without_a_tenant_fails_without_echoing_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    with pytest.raises(ConfigurationError, match=r"\[github.tenant\]") as raised:
        GitHubSettings()

    assert private_key_pem().splitlines()[5] not in str(raised.value)


def test_a_key_that_is_not_a_pem_fails_without_echoing_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path, environment=TENANT)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", "ghp_not-a-pem-0001")

    with pytest.raises(ConfigurationError, match="PEM") as raised:
        GitHubSettings()

    assert "ghp_not-a-pem-0001" not in str(raised.value)


def _ec_private_key_pem() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode(
        "ascii"
    )


@pytest.mark.parametrize(
    "key",
    [
        pytest.param("not-a-key -----BEGIN", id="substring"),
        pytest.param("-----BEGIN PRIVATE KEY-----\ncorrupt\n-----END PRIVATE KEY-----", id="corrupt"),
        pytest.param(public_key_pem(), id="public"),
        pytest.param(_ec_private_key_pem(), id="ec"),
    ],
)
def test_a_key_that_does_not_load_as_an_rsa_private_key_fails_without_echoing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    """The key is loaded at boot, so a key that cannot sign RS256 fails here, not on the first request."""
    install_github_files(tmp_path, environment=TENANT)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", key)

    with pytest.raises(ConfigurationError, match="RSA private key") as raised:
        GitHubSettings()

    body = [line for line in key.splitlines() if not line.startswith("-----")]
    assert [line for line in body if line in str(raised.value)] == []


def test_a_key_with_escaped_newlines_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_github_files(tmp_path, environment=TENANT)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem().replace("\n", "\\n"))

    assert GitHubSettings().private_key_pem() == private_key_pem()


@pytest.mark.parametrize(
    "organizations",
    [
        "[]",
        '["cds-snc", "CDS-SNC"]',
        '["cds snc"]',
        '["-cds"]',
        '["cds--snc"]',
        '["cds/../repos"]',
        f'["{"a" * 40}"]',
    ],
)
def test_an_invalid_organisation_list_fails_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, organizations: str
) -> None:
    """Every listed login is a GitHub login, so it is always safe in an API path, and listed once."""
    install_github_files(tmp_path, environment=_entry(organizations))
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    with pytest.raises(ConfigurationError, match="organizations"):
        GitHubSettings()


@pytest.mark.parametrize(
    "api_url",
    [
        "http://api.github.com",
        "api.github.com",
        "",
        "https://github.example/api/v3?tenant=x",
        "https://github.example/api/v3?",
        "https://github.example/api/v3#frag",
        "https://user:pass@github.example/api/v3",
    ],
)
def test_an_api_url_off_https_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api_url: str) -> None:
    install_github_files(tmp_path, environment=_entry(extra=f'api_url = "{api_url}"\n'))
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    with pytest.raises(ConfigurationError, match="api_url"):
        GitHubSettings()


@pytest.mark.parametrize("app_id", ["0", "-1"])
def test_a_non_positive_app_id_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, app_id: str) -> None:
    install_github_files(tmp_path, environment=f'[github.tenant]\napp_id = {app_id}\norganizations = ["cds-snc"]\n')
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    with pytest.raises(ConfigurationError, match="app_id"):
        GitHubSettings()


@pytest.mark.parametrize(
    ("files", "key"),
    [
        ("[github]\ntimeout = 10\n", "timeout"),
        (_entry(extra="installation_id = 5\n"), "installation_id"),
    ],
)
def test_an_unknown_key_fails_naming_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: str, key: str) -> None:
    install_github_files(tmp_path, environment=files)
    monkeypatch.setenv("GITHUB__PRIVATE_KEY", private_key_pem())

    with pytest.raises(ConfigurationError, match=key):
        GitHubSettings()
