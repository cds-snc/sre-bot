"""The values the repository's development files give the security slice.

Each test installs the real base file and one development file and builds the
slice with no .env file and no SECURITY__ variable, so it sees exactly what a
process started with that ENVIRONMENT would read: no trusted issuer, no token
rule and the dev bypass off with no token. No development file holds the
bypass token.
"""

import tomllib
from collections.abc import Iterator

import pytest

from contracts.configuration import install_configuration_files
from infrastructure.security.settings import SecuritySettings
from server.configuration import CONFIG_DIR, load_configuration_files

pytestmark = pytest.mark.unit

_ENVIRONMENTS = ("local", "ci")
_DEVELOPMENT_FILES = ("base.toml", "ci.toml", "local.toml")


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No SECURITY__ variable reaches the slice, so only the files decide."""
    for field in SecuritySettings.model_fields:
        monkeypatch.delenv(f"SECURITY__{field.upper()}", raising=False)
    yield


def _settings_for(environment: str) -> SecuritySettings:
    install_configuration_files(load_configuration_files(environment))
    return SecuritySettings(_env_file=None)


@pytest.mark.parametrize("environment", ("local", "ci"))
def test_development_files_set_no_token_type(environment: str) -> None:
    """Local and ci trust no issuer from the files, so no token rule applies there."""
    assert all(entry.token_type is None for entry in _settings_for(environment).issuers)


@pytest.mark.parametrize("environment", _ENVIRONMENTS)
def test_dev_bypass_is_off_in_every_development_file(environment: str) -> None:
    """No checked-in file turns the dev bypass on; a developer opts in through their own .env."""
    settings = _settings_for(environment)

    assert settings.dev_bypass_enabled is False
    assert settings.dev_bypass_token is None


@pytest.mark.parametrize("environment", ("local", "ci"))
def test_development_files_trust_no_issuer(environment: str) -> None:
    """Local and ci trust no issuer from the files; a developer adds the local token server through .env."""
    assert _settings_for(environment).issuers == []


def test_no_configuration_file_holds_the_bypass_token() -> None:
    """The bypass token is a secret: no development file sets it in any table."""
    for path in (CONFIG_DIR / name for name in _DEVELOPMENT_FILES):
        security = tomllib.loads(path.read_text(encoding="utf-8")).get("security", {})

        assert "dev_bypass_token" not in security, path
