"""Validation of the [rate_limit_store] slice and the checked-in values per environment.

Slice rules hold in every environment: IAM authentication needs the user, the
cache name and TLS; TLS on a single-node URI is said by its scheme. The
environment rule is checked by the host before it builds the limiter: a network
store without authentication is accepted only in local and ci. The checked-in
files are loaded as a task with that ENVIRONMENT would load them, with no .env
file and no RATE_LIMIT_STORE__ variable: local and ci use the in-process store,
production the IAM-authenticated cluster endpoint over TLS.
"""

import os
from collections.abc import Iterator
from typing import Any

import pytest

from contracts.configuration import ConfigurationError, SettingError, install_configuration_files
from infrastructure.rate_limit.settings import RateLimitStoreSettings, check_store_allowed_in
from server.configuration import load_configuration_files

pytestmark = pytest.mark.unit

IAM = {"identity": "aws_iam", "user_id": "sre-bot-rate-limit", "cache_name": "sre-bot-rate-limit", "tls": True}
CLUSTER_URI = "async+valkey+cluster://cache.example:6379"


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No RATE_LIMIT_STORE__ variable reaches the slice, so only the files and arguments decide."""
    for key in tuple(os.environ):
        if key.upper().startswith("RATE_LIMIT_STORE__"):
            monkeypatch.delenv(key, raising=False)
    yield


def _settings(**values: Any) -> RateLimitStoreSettings:
    return RateLimitStoreSettings(_env_file=None, **values)


def test_defaults_are_the_in_process_store_without_authentication():
    settings = _settings()

    assert settings.uri == "async+memory://"
    assert settings.identity == "none"
    assert settings.tls is False
    assert settings.key_prefix == "sre-bot-rl"
    assert settings.timeout_seconds == 0.25
    assert settings.unavailable_report_interval_seconds == 60


def test_iam_authentication_over_tls_with_user_and_cache_is_accepted():
    settings = _settings(uri=CLUSTER_URI, **IAM)

    assert settings.identity == "aws_iam"


@pytest.mark.parametrize("missing", ["user_id", "cache_name"])
def test_iam_authentication_without_user_or_cache_is_refused(missing):
    values = {**IAM, missing: ""}

    with pytest.raises(ConfigurationError, match=missing):
        _settings(uri=CLUSTER_URI, **values)


def test_iam_authentication_without_tls_is_refused():
    with pytest.raises(ConfigurationError, match="tls"):
        _settings(uri=CLUSTER_URI, **{**IAM, "tls": False})


def test_iam_authentication_on_the_in_process_store_is_refused():
    with pytest.raises(ConfigurationError, match="network store"):
        _settings(uri="async+memory://", **IAM)


@pytest.mark.parametrize(
    ("uri", "tls"), [("async+valkey://cache.example:6379", True), ("async+valkeys://cache.example:6379", False)]
)
def test_single_node_tls_must_match_the_scheme(uri, tls):
    with pytest.raises(ConfigurationError, match="scheme"):
        _settings(uri=uri, tls=tls)


def test_an_unsupported_scheme_is_refused():
    with pytest.raises(ConfigurationError, match="uri"):
        _settings(uri="redis://cache.example:6379")


@pytest.mark.parametrize("environment", ["local", "ci"])
def test_network_store_without_authentication_is_allowed_in_local_and_ci(environment):
    check_store_allowed_in(_settings(uri="async+valkey://valkey:6379"), environment)


def test_network_store_without_authentication_is_refused_in_production():
    with pytest.raises(SettingError, match="rate_limit_store.identity"):
        check_store_allowed_in(_settings(uri="async+valkey://valkey:6379"), "production")


def test_authenticated_store_and_the_in_process_store_are_allowed_in_production():
    check_store_allowed_in(_settings(uri=CLUSTER_URI, **IAM), "production")
    check_store_allowed_in(_settings(), "production")


@pytest.mark.parametrize("environment", ["local", "ci"])
def test_local_and_ci_files_use_the_in_process_store(environment):
    install_configuration_files(load_configuration_files(environment))

    settings = RateLimitStoreSettings(_env_file=None)

    assert settings.uri == "async+memory://"
    assert settings.identity == "none"


def test_production_file_uses_the_iam_authenticated_cluster_over_tls():
    install_configuration_files(load_configuration_files("production"))

    settings = RateLimitStoreSettings(_env_file=None)

    assert settings.uri.startswith("async+valkey+cluster://")
    assert settings.uri.endswith(":6379")
    assert ".placeholder.invalid" not in settings.uri
    assert ".serverless.cac1.cache.amazonaws.com:" in settings.uri
    assert settings.tls is True
    assert settings.identity == "aws_iam"
    assert settings.user_id == "sre-bot-rate-limit"
    assert settings.cache_name == "sre-bot-rate-limit"
    check_store_allowed_in(settings, "production")
