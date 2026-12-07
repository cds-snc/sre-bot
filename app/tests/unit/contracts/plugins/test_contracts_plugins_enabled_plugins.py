"""The enabled-plugins value the host publishes: which entry points this process loaded.

The value is built from plain names, so the assertions read ``is_enabled`` for a
loaded name, a name the configuration switched off and a name nothing installs,
and that the value cannot be changed once built.
"""

import dataclasses

import pytest

from contracts.plugins.enablement import EnabledPlugins

pytestmark = pytest.mark.unit


def test_a_loaded_plugin_is_enabled() -> None:
    enabled = EnabledPlugins(names=frozenset({"incident.response", "incident.postmortem"}))

    assert enabled.is_enabled("incident.postmortem")


def test_a_switched_off_and_an_unknown_plugin_both_read_as_not_enabled() -> None:
    enabled = EnabledPlugins(names=frozenset({"incident.response"}))

    assert not enabled.is_enabled("incident.postmortem")
    assert not enabled.is_enabled("no.such.plugin")


def test_the_value_cannot_be_changed() -> None:
    enabled = EnabledPlugins(names=frozenset())

    with pytest.raises(dataclasses.FrozenInstanceError):
        enabled.names = frozenset({"incident.postmortem"})  # type: ignore[misc]
