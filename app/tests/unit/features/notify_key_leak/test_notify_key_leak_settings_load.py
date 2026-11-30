"""Unit tests for the [notify_api_key_leak] slice in the Notify key-leak feature."""

import pytest

from capabilities.webhooks.settings import WebhooksSettings
from contracts.configuration import ConfigurationError, install_configuration_files
from features.notify_key_leak.settings import (
    NotifyApiKeyLeakSettings,
    get_notify_api_key_leak_settings,
)
from server.configuration import load_configuration_files

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOTIFY_API_KEY_LEAK__CHANNEL_ID", raising=False)
    monkeypatch.delenv("NOTIFY_API_KEY_LEAK__ONCALL_GROUP_ID", raising=False)
    get_notify_api_key_leak_settings.cache_clear()
    yield
    get_notify_api_key_leak_settings.cache_clear()


@pytest.mark.parametrize(
    ("environment", "channel_id", "oncall_group_id"),
    [("local", "C033L7RGCT0", ""), ("ci", "C033L7RGCT0", ""), ("production", "CNWA63606", "S0BNW0G8CFK")],
)
def test_values_per_environment(environment: str, channel_id: str, oncall_group_id: str) -> None:
    """Each environment file chooses the channel and the on-call group."""
    install_configuration_files(load_configuration_files(environment))

    settings = NotifyApiKeyLeakSettings()

    assert (settings.channel_id, settings.oncall_group_id) == (channel_id, oncall_group_id)


def test_environment_variable_overrides_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """NOTIFY_API_KEY_LEAK__CHANNEL_ID beats the file value."""
    monkeypatch.setenv("NOTIFY_API_KEY_LEAK__CHANNEL_ID", "COVERRIDE")

    assert NotifyApiKeyLeakSettings().channel_id == "COVERRIDE"


def test_unknown_key_is_forbidden() -> None:
    """An unknown key in the table is refused."""
    with pytest.raises(ConfigurationError, match="not_a_key"):
        NotifyApiKeyLeakSettings(not_a_key="x")  # type: ignore[call-arg]


def test_provider_returns_singleton() -> None:
    """The provider caches the slice for the process."""
    assert get_notify_api_key_leak_settings() is get_notify_api_key_leak_settings()


def test_the_bounds_have_defaults() -> None:
    """The base file and the slice agree on every bound's default."""
    install_configuration_files(load_configuration_files("local"))

    settings = NotifyApiKeyLeakSettings()

    assert (settings.revoke_timeout_seconds, settings.connect_retries) == (2.0, 0)
    assert (settings.post_timeout_seconds, settings.max_value_chars) == (2, 200)


@pytest.mark.parametrize("environment", ["local", "ci", "production"])
def test_one_revocation_and_one_post_fit_the_inbox_deadline(environment: str) -> None:
    """The handler runs inside [webhooks] inline_processing_deadline_seconds: a bound past it is always cancelled."""
    install_configuration_files(load_configuration_files(environment))

    settings = NotifyApiKeyLeakSettings()

    assert settings.revoke_timeout_seconds + settings.post_timeout_seconds < WebhooksSettings().inline_processing_deadline_seconds
