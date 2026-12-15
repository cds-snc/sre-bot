"""Unit tests for the [webhooks] SNS sender-account keys: their bounds and what each environment resolves.

The slice is built from keyword arguments for the bounds, and from the real loader for each
development environment's checked-in files. A deployment's own list and mode are its
organisation's values, so no test reads the production file: the validator is exercised through
keyword arguments, and the plugin builds the slice when it registers its job at startup, so an
invalid deployed file fails boot.
"""

from collections.abc import Iterator

import pytest

from capabilities.webhooks.domain.sns_senders import SnsSenderMode
from capabilities.webhooks.settings import WebhooksSettings, get_webhooks_settings
from contracts.configuration import ConfigurationError, install_configuration_files, is_env_only
from server.configuration.loader import load_configuration_files

pytestmark = pytest.mark.unit

ACCOUNT = "3" * 12


@pytest.fixture(autouse=True)
def _fresh_settings() -> Iterator[None]:
    get_webhooks_settings.cache_clear()
    yield
    get_webhooks_settings.cache_clear()


def test_defaults_list_no_account_and_report_only() -> None:
    settings = WebhooksSettings()

    assert settings.sns_sender_accounts == ()
    assert settings.sns_sender_account_mode is SnsSenderMode.REPORT_ONLY
    assert settings.sns_sender_account_groups == ()
    assert settings.sns_sender_excluded_account_groups == ()


@pytest.mark.parametrize("key", ["sns_sender_account_groups", "sns_sender_excluded_account_groups"])
def test_the_account_groups_come_from_the_environment_only(key: str) -> None:
    """Group ids map the organisation, so they are non-public values that no configuration file holds."""
    assert is_env_only(WebhooksSettings.model_fields[key])


@pytest.mark.parametrize("key", ["sns_sender_account_groups", "sns_sender_excluded_account_groups"])
@pytest.mark.parametrize("groups", [("",), ("group a",), (" group-a",), ("group-a", "group-a")])
def test_a_blank_spaced_or_repeated_group_is_refused(key: str, groups: tuple[str, ...]) -> None:
    with pytest.raises(ConfigurationError):
        WebhooksSettings(**{key: groups})


def test_a_group_both_included_and_excluded_is_refused() -> None:
    """Excluded wins, so the group would silently add nothing."""
    with pytest.raises(ConfigurationError):
        WebhooksSettings(sns_sender_account_groups=("group-a",), sns_sender_excluded_account_groups=("group-a",))


@pytest.mark.parametrize("max_age", [14, 15])
def test_a_maximum_age_not_above_the_refresh_interval_is_refused(max_age: int) -> None:
    """Otherwise every snapshot would expire before the run that renews it."""
    with pytest.raises(ConfigurationError):
        WebhooksSettings(sns_sender_groups_refresh_minutes=15, sns_sender_groups_max_age_minutes=max_age)


@pytest.mark.parametrize("account", ["12345678901", "1234567890123", "12345678901a", " 123456789012"])
def test_an_account_that_is_not_twelve_digits_is_refused(account: str) -> None:
    with pytest.raises(ConfigurationError):
        WebhooksSettings(sns_sender_accounts=(account,))


def test_an_account_listed_twice_is_refused() -> None:
    with pytest.raises(ConfigurationError):
        WebhooksSettings(sns_sender_accounts=(ACCOUNT, ACCOUNT))


def test_an_unknown_mode_is_refused() -> None:
    with pytest.raises(ConfigurationError):
        WebhooksSettings(sns_sender_account_mode="monitor")  # type: ignore[arg-type]


def test_the_policy_carries_the_accounts_and_the_mode() -> None:
    settings = WebhooksSettings(sns_sender_accounts=(ACCOUNT,), sns_sender_account_mode=SnsSenderMode.ENFORCE)

    policy = settings.sns_sender_policy()

    assert policy.accounts == frozenset({ACCOUNT})
    assert policy.mode is SnsSenderMode.ENFORCE
    assert policy.max_topic_arn_chars == settings.sns_topic_arn_max_chars


@pytest.mark.parametrize("environment", ["ci", "local"])
def test_development_environments_list_no_sender_account(environment: str) -> None:
    install_configuration_files(load_configuration_files(environment))

    settings = WebhooksSettings()

    assert settings.sns_sender_accounts == ()
    assert settings.sns_sender_account_mode is SnsSenderMode.REPORT_ONLY
    assert settings.sns_sender_account_groups == ()
