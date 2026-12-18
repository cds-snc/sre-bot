"""Unit tests for the infrastructure.logging settings slice.

LoggingSettings reads the [logging] table of the checked-in configuration files
(installed by the root conftest for ENVIRONMENT=ci) with LOGGING__ environment
overrides. The .env file is disabled where an environment value is asserted.
"""

import pytest

from contracts.configuration import ConfigurationError, ConfigurationSlice
from infrastructure.logging.settings import LoggingSettings, get_logging_settings

pytestmark = pytest.mark.unit


class TestLoggingSettingsSlice:
    """LoggingSettings is a configuration-file slice owning the [logging] table."""

    def test_is_a_configuration_slice_for_the_logging_table(self):
        config = LoggingSettings.model_config
        assert issubclass(LoggingSettings, ConfigurationSlice)
        assert config.get("toml_table_header") == ("logging",)
        assert config.get("env_prefix") == "LOGGING__"
        assert config.get("extra") == "forbid"


class TestLoggingSettingsEnvParsing:
    """LOGGING__<FIELD> environment variables override the files."""

    def test_reads_log_level_from_env(self, monkeypatch):
        monkeypatch.setenv("LOGGING__LOG_LEVEL", "DEBUG")
        assert LoggingSettings(_env_file=None).log_level == "DEBUG"

    def test_reads_redaction_extra_keys_from_env_as_json_array(self, monkeypatch):
        monkeypatch.setenv("LOGGING__REDACTION_EXTRA_KEYS", '["ssn", "custom_secret"]')
        assert LoggingSettings(_env_file=None).redaction_extra_keys == ("ssn", "custom_secret")

    def test_old_bare_names_are_not_read(self, monkeypatch):
        """No alias: LOG_LEVEL and REDACTION_EXTRA_KEYS no longer configure logging."""
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("REDACTION_EXTRA_KEYS", '["ssn"]')

        settings = LoggingSettings(_env_file=None)

        assert settings.log_level == "INFO"
        assert settings.redaction_extra_keys == ()


class TestGetLoggingSettingsSingleton:
    """get_logging_settings() is a cached singleton provider."""

    def test_get_logging_settings_returns_singleton(self):
        get_logging_settings.cache_clear()
        assert get_logging_settings() is get_logging_settings()
        get_logging_settings.cache_clear()


class TestLoggingSettingsRedactedRouteTemplates:
    """redacted_route_templates names the routes whose last path segment is a credential."""

    def test_defaults_to_the_webhook_routes(self):
        """Built without any file, the templates are the bare and versioned webhook routes."""
        assert LoggingSettings.model_construct().redacted_route_templates == ("/hook/{webhook_id}", "/api/v1/hook/{webhook_id}")

    def test_reads_templates_from_env_as_json_array(self, monkeypatch):
        monkeypatch.setenv("LOGGING__REDACTED_ROUTE_TEMPLATES", '["/hook/{webhook_id}", "/secret/{key}"]')
        assert LoggingSettings(_env_file=None).redacted_route_templates == ("/hook/{webhook_id}", "/secret/{key}")

    @pytest.mark.parametrize("template", ["hook/{webhook_id}", "/hook/", "/hook/{webhook_id}/x", "/{id}", "/hook/{bad name}", ""])
    def test_rejects_a_template_without_a_prefix_and_a_final_placeholder(self, template):
        """A template is a path prefix ending in a slash, then one ``{name}`` placeholder as its last segment."""
        with pytest.raises(ConfigurationError, match="redacted_route_templates"):
            LoggingSettings(_env_file=None, redacted_route_templates=(template,))


def test_a_malformed_template_error_names_its_position_never_its_value():
    """The validation error says which entry is malformed by position, without echoing the configured text."""
    with pytest.raises(ConfigurationError) as raised:
        LoggingSettings(_env_file=None, redacted_route_templates=("/hook/{webhook_id}", "/leaky-secret-text/"))

    assert "positions [1]" in str(raised.value)
    assert "leaky-secret-text" not in str(raised.value)


class TestLoggingSettingsUserAgentCap:
    """user_agent_max_chars caps the caller's user agent on the access event."""

    def test_defaults_to_256(self):
        """The ci files give the base default."""
        assert LoggingSettings(_env_file=None).user_agent_max_chars == 256

    def test_reads_the_cap_from_env(self, monkeypatch):
        monkeypatch.setenv("LOGGING__USER_AGENT_MAX_CHARS", "64")
        assert LoggingSettings(_env_file=None).user_agent_max_chars == 64

    @pytest.mark.parametrize("value", [31, 2049])
    def test_rejects_a_cap_outside_32_to_2048(self, value):
        with pytest.raises(ConfigurationError, match="user_agent_max_chars"):
            LoggingSettings(_env_file=None, user_agent_max_chars=value)

    @pytest.mark.parametrize("value", [32, 2048])
    def test_accepts_both_bounds(self, value):
        assert LoggingSettings(_env_file=None, user_agent_max_chars=value).user_agent_max_chars == value
