"""Unit tests for the [server] slice and the HostInfo built from it."""

import importlib
from dataclasses import dataclass
from pathlib import Path

import pytest

from contracts.configuration import ConfigurationError, install_configuration_files, uninstall_configuration_files
from server.configuration import IdentitySettings, ServerSettings, build_host_info

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class _Files:
    environment: str
    paths: tuple[Path, ...]


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "SERVER__PUBLIC_BASE_URL",
        "SERVER__SRE_TEST_CHANNEL_ID",
        "SERVER__MAX_BODY_BYTES",
        "SERVER__REQUEST_ID_MAX_CHARS",
        "SERVER__MAX_VALIDATION_ERRORS",
        "SERVER__IDEMPOTENCY_KEY_MAX_CHARS",
    ):
        monkeypatch.delenv(name, raising=False)


def test_base_defaults_under_the_ci_files() -> None:
    """The ci files give the base defaults, with an empty test channel."""
    settings = ServerSettings()

    assert settings.public_base_url == "http://127.0.0.1:8000"
    assert settings.sre_test_channel_id == ""
    assert settings.max_body_bytes == 524_288
    assert settings.max_validation_errors == 20
    assert settings.idempotency_key_max_chars == 255


def test_prefixed_environment_variable_beats_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """SERVER__PUBLIC_BASE_URL overrides the file value."""
    monkeypatch.setenv("SERVER__PUBLIC_BASE_URL", "https://override.example")

    assert ServerSettings().public_base_url == "https://override.example"


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_body_cap_below_one_byte_fails_naming_the_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """A cap that would refuse every body is a configuration defect, reported by key."""
    monkeypatch.setenv("SERVER__MAX_BODY_BYTES", value)

    with pytest.raises(Exception, match="max_body_bytes"):
        ServerSettings()


def test_unknown_key_in_the_table_fails_naming_it(tmp_path: Path) -> None:
    """A key outside the slice fails, and the message names the key."""
    base = tmp_path / "base.toml"
    environment = tmp_path / "ci.toml"
    base.write_text('[server]\npublic_base_url = "http://x"\nnot_a_key = 1\n')
    environment.write_text("")
    install_configuration_files(_Files("ci", (base, environment)))

    with pytest.raises(Exception, match="not_a_key"):
        ServerSettings()


def test_building_before_install_raises() -> None:
    """The slice cannot be built before the configuration phase."""
    uninstall_configuration_files()

    with pytest.raises(ConfigurationError):
        ServerSettings()


def test_fields_have_no_alias() -> None:
    """Every field reads only its prefixed name."""
    for field in ServerSettings.model_fields.values():
        assert field.alias is None
        assert field.validation_alias is None
    assert set(ServerSettings.model_fields) == {
        "public_base_url",
        "sre_test_channel_id",
        "max_body_bytes",
        "request_id_max_chars",
        "max_validation_errors",
        "idempotency_key_max_chars",
    }


@pytest.mark.parametrize("value", [15, 256])
def test_request_id_max_chars_outside_its_bounds_is_refused(value: int) -> None:
    """The inbound request id cap is bounded to 16 to 255 characters."""
    with pytest.raises(Exception, match="request_id_max_chars"):
        ServerSettings(request_id_max_chars=value)


@pytest.mark.parametrize("value", [15, 1025])
def test_idempotency_key_max_chars_outside_its_bounds_is_refused(value: int) -> None:
    """The Idempotency-Key cap is bounded to 16 to 1024 characters."""
    with pytest.raises(Exception, match="idempotency_key_max_chars"):
        ServerSettings(idempotency_key_max_chars=value)


@pytest.mark.parametrize("value", [16, 1024])
def test_idempotency_key_max_chars_at_its_bounds_is_accepted(value: int) -> None:
    """Both ends of the Idempotency-Key cap's range are valid."""
    assert ServerSettings(idempotency_key_max_chars=value).idempotency_key_max_chars == value


def test_idempotency_key_max_chars_reads_its_prefixed_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    """SERVER__IDEMPOTENCY_KEY_MAX_CHARS overrides the file value."""
    monkeypatch.setenv("SERVER__IDEMPOTENCY_KEY_MAX_CHARS", "64")

    assert ServerSettings().idempotency_key_max_chars == 64


def test_a_validation_error_cap_below_one_is_refused() -> None:
    """A 422 that may list no failure is a configuration defect, reported by key."""
    with pytest.raises(Exception, match="max_validation_errors"):
        ServerSettings(max_validation_errors=0)


def test_build_host_info_maps_identity_and_server() -> None:
    """HostInfo carries the identity's environment and sha and the server's public address."""
    identity = IdentitySettings(environment="production", git_sha="abc")
    server = ServerSettings(public_base_url="https://sre.example")

    info = build_host_info(identity, server)

    assert (info.environment, info.git_sha, info.public_base_url) == ("production", "abc", "https://sre.example")


@pytest.mark.parametrize(
    "module",
    ["infrastructure.configuration.app", "infrastructure.configuration.infrastructure.server"],
)
def test_retired_settings_modules_no_longer_exist(module: str) -> None:
    """AppSettings, the old ServerSettings and DevSettings are gone."""
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module)
