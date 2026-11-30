"""Unit tests for event listeners registered through a plugin's scoped Slack registrar.

The scoped registrar delegates to a recording fake, or to the real provider to
show that a refused registration reaches the caller. Event types are Slack's
own names, so the plugin prefix required of action and view ids does not apply.
"""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import SecretStr

from integrations.slack.formatter import SlackBlockKitFormatter
from integrations.slack.provider import SlackPlatformProvider
from integrations.slack.settings import SlackSettings
from server.plugins.slack_registrar import PluginSlackRegistrar
from tests.factories.slack import FakeSlackRegistrar

pytestmark = pytest.mark.unit


def listener(**_: Any) -> None:
    """Stand-in event listener."""


def test_an_event_type_passes_through_without_the_plugin_prefix() -> None:
    host = FakeSlackRegistrar()

    PluginSlackRegistrar(host, "incident.response").register_event("reaction_added", listener)

    assert host.events == {"reaction_added": listener}


def test_two_plugins_cannot_listen_to_the_same_event_type() -> None:
    settings = SimpleNamespace(app_token=SecretStr("xapp-test"), bot_token=SecretStr("xoxb-test"))
    host = SlackPlatformProvider(settings=cast(SlackSettings, settings), formatter=SlackBlockKitFormatter())
    PluginSlackRegistrar(host, "incident.response").register_event("reaction_added", listener)

    with pytest.raises(ValueError, match="reaction_added"):
        PluginSlackRegistrar(host, "access.sync").register_event("reaction_added", listener)
