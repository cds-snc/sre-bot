"""The incident.postmortem plugin's hookimpls: what it registers on the Slack registrar and the translation registry.

The hookimpls are called directly with the fake Slack registrar, which records each
command, block action, view submission and attachment alias, and with a recording i18n
registry. Assertions name the ids Slack sends back and the catalogue location, so a
handler that stops being reachable through the plugin fails here.
"""

from pathlib import Path

import pytest

from contracts.i18n.resources import I18nResourceSpec
from features.incident.common.vocabulary import SCHEDULE_POSTMORTEM_ACTION_ID
from features.incident.postmortem import plugin
from features.incident.postmortem.entrypoints.slack import LEGACY_SCHEDULE_VALUES, SCHEDULE_ATTACHMENT_ID
from features.incident.postmortem.entrypoints.slack_views import (
    CANCEL_ACTION_ID,
    OPTIONAL_ACTION_ID,
    REQUIRED_ACTION_ID,
    RESCHEDULE_ACTION_ID,
    RESCHEDULE_CALLBACK_ID,
    SCHEDULE_CALLBACK_ID,
    START_AFTER_ACTION_ID,
)
from tests.factories.incident import incident_scopes
from tests.factories.slack import FakeSlackRegistrar

pytestmark = pytest.mark.unit


class _Registry:
    def __init__(self) -> None:
        self.specs: list[I18nResourceSpec] = []

    def register(self, spec: I18nResourceSpec) -> None:
        self.specs.append(spec)


def _registered() -> FakeSlackRegistrar:
    registrar = FakeSlackRegistrar(service_scopes=incident_scopes())
    plugin.register_slack_commands(registrar=registrar)
    return registrar


def test_the_schedule_command_is_registered_under_sre_incident() -> None:
    [command] = _registered().commands

    assert (command["command"], command["parent"]) == ("schedule", "sre.incident")


def test_the_view_previews_submissions_buttons_and_stale_notice_button_are_registered() -> None:
    registrar = _registered()

    assert set(registrar.block_actions) == {
        REQUIRED_ACTION_ID,
        OPTIONAL_ACTION_ID,
        START_AFTER_ACTION_ID,
        SCHEDULE_POSTMORTEM_ACTION_ID,
        RESCHEDULE_ACTION_ID,
        CANCEL_ACTION_ID,
    }
    assert set(registrar.view_submissions) == {SCHEDULE_CALLBACK_ID, RESCHEDULE_CALLBACK_ID}


def test_posted_attachment_notices_reach_the_schedule_button_through_the_value_scoped_alias() -> None:
    registrar = _registered()

    assert set(registrar.attachment_actions) == {SCHEDULE_ATTACHMENT_ID}
    assert registrar.legacy_callback_values == {("archive_channel", "schedule_retro"): SCHEDULE_ATTACHMENT_ID}
    assert LEGACY_SCHEDULE_VALUES == {"archive_channel": ("schedule_retro",)}


def test_the_postmortem_catalogue_is_registered_from_its_locales_directory() -> None:
    registry = _Registry()

    plugin.register_i18n_resources(registry=registry)

    [spec] = registry.specs
    assert (spec.owner, spec.domain, spec.format) == ("features.incident.postmortem", "incident_postmortem", "yaml")
    assert Path(spec.path) == Path(plugin.__file__).parent / "locales"
