"""Unit tests for the [webhooks] SNS sender-account keys: their bounds and what each environment resolves.

The slice is built from keyword arguments for the bounds, and from the real loader for each
environment's checked-in files. A deployment's own list and mode are its organisation's values, so
the deployment file is asserted only to load: the slice's validator refuses a malformed or repeated
account id, and no count, id or mode of one organisation is pinned in a test.
"""

from collections.abc import Iterator

import pytest

from capabilities.webhooks.domain.sns_senders import SnsSenderMode
from capabilities.webhooks.settings import WebhooksSettings, get_webhooks_settings
from contracts.configuration import ConfigurationError, install_configuration_files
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


def test_the_production_file_loads_a_valid_sender_list() -> None:
    install_configuration_files(load_configuration_files("production"))

    settings = WebhooksSettings()

    assert isinstance(settings.sns_sender_accounts, tuple)
    assert settings.sns_sender_account_mode in tuple(SnsSenderMode)
