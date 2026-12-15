"""What the incident.postmortem plugin requires at boot, resolved as the host resolves it.

``register_requirements`` is called directly. Resolution goes through the host's
``is_requirement_met`` over the real settings slices, built from the installed ci files
(which configure no retro calendar, no Canada Holidays API and no report ids) with an environment
override where a case configures one, so a key that is not configured fails boot naming
it, and a configured one resolves through the slice the configuration phase builds.
"""

from collections.abc import Iterator

import pytest

from contracts.plugins.requirements import Requirement
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.postmortem import plugin
from features.incident.postmortem.settings import get_incident_postmortem_settings
from integrations.canada_holidays.settings import get_canada_holidays_settings
from server.plugins.requirements import is_requirement_met
from tests.factories.incident import FakeConfiguredSystems

pytestmark = pytest.mark.unit

SLACK_AND_GOOGLE = FakeConfiguredSystems({WorkplaceSystem.SLACK: "T0123", WorkplaceSystem.GOOGLE: "C0abc"})
CALENDAR = Requirement("incident_postmortem.calendar_id")
HOLIDAYS = Requirement("canada_holidays.tenant")


@pytest.fixture(autouse=True)
def _fresh_slices(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("INCIDENT_POSTMORTEM__CALENDAR_ID", raising=False)
    monkeypatch.delenv("CANADA_HOLIDAYS__TENANT", raising=False)
    get_incident_postmortem_settings.cache_clear()
    get_canada_holidays_settings.cache_clear()
    get_incident_core_settings.cache_clear()
    yield
    get_incident_postmortem_settings.cache_clear()
    get_canada_holidays_settings.cache_clear()
    get_incident_core_settings.cache_clear()


def _build() -> None:
    get_incident_postmortem_settings()
    get_canada_holidays_settings()
    get_incident_core_settings()


def test_the_plugin_requires_slack_google_the_retro_calendar_the_holidays_api_and_the_report_ids() -> None:
    assert plugin.register_requirements() == (
        Requirement("slack.tenant"),
        Requirement("google_workspace.tenant"),
        CALENDAR,
        HOLIDAYS,
        Requirement("incident_core.folder_id"),
        Requirement("incident_core.report_template_id"),
    )


def test_no_ai_writing_requirement_is_declared() -> None:
    """The report draft's AI writing is optional, so neither the model nor the gateway is required."""
    settings = {requirement.setting for requirement in plugin.register_requirements()}

    assert not settings & {"ai_writing.model", "openai.tenant"}


def test_every_requirement_resolves_once_the_calendar_and_the_holidays_api_are_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INCIDENT_POSTMORTEM__CALENDAR_ID", "retro@group.calendar.google.com")
    monkeypatch.setenv("CANADA_HOLIDAYS__TENANT", '{"base_url": "https://canada-holidays.ca/api/v1"}')
    monkeypatch.setenv("INCIDENT_CORE__FOLDER_ID", "F0INCIDENTS")
    monkeypatch.setenv("INCIDENT_CORE__REPORT_TEMPLATE_ID", "T0TEMPLATE")
    _build()

    assert [
        requirement for requirement in plugin.register_requirements() if not is_requirement_met(requirement, SLACK_AND_GOOGLE)
    ] == []


def test_an_empty_retro_calendar_id_is_unmet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CANADA_HOLIDAYS__TENANT", '{"base_url": "https://canada-holidays.ca/api/v1"}')
    _build()

    assert not is_requirement_met(CALENDAR, SLACK_AND_GOOGLE)
    assert is_requirement_met(HOLIDAYS, SLACK_AND_GOOGLE)


def test_a_missing_holidays_api_tenant_is_unmet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_POSTMORTEM__CALENDAR_ID", "retro@group.calendar.google.com")
    _build()

    assert not is_requirement_met(HOLIDAYS, SLACK_AND_GOOGLE)
    assert is_requirement_met(CALENDAR, SLACK_AND_GOOGLE)
