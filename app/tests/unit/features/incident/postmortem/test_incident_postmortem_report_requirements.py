"""The postmortem plugin cannot boot without the incident document ids the report draft copies, and boots without AI writing.

The plugin module is registered on a fresh plugin manager under its entry-point name and
the host resolves its declarations. Both tenants, the retro calendar and the Canada
Holidays API are configured, and the built [incident_core] slice is a real
``IncidentCoreSettings`` with one id left empty, as the configuration phase builds it
from the environment. Boot must stop with one CRITICAL ``plugin_boot_failed`` event
naming exactly that key, and no value is logged. An [ai_writing] slice built with no
model must not stop boot: the draft then answers that AI writing is not set up.
"""

from collections.abc import Mapping

import pluggy
import pytest
import structlog
from structlog.testing import capture_logs

from capabilities.ai_writing.settings import AIWritingSettings
from contracts.plugins.hookspecs import FeatureLifecycleSpecs
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import IncidentCoreSettings
from features.incident.postmortem import plugin
from features.incident.postmortem.settings import IncidentPostmortemSettings
from integrations.canada_holidays.settings import CanadaHolidaysSettings, CanadaHolidaysTenant
from server.plugins import requirements as host
from server.plugins.requirements import PluginRequirementsUnmetError, resolve_requirements

pytestmark = pytest.mark.unit


class _AllSystems(ConfiguredSystems):
    def tenants(self) -> Mapping[WorkplaceSystem, str]:
        return {WorkplaceSystem.SLACK: "T0SLACK", WorkplaceSystem.GOOGLE: "C0GOOGLE"}


def _boot(monkeypatch: pytest.MonkeyPatch, settings: IncidentCoreSettings, model: str = "gpt-test") -> None:
    writing = AIWritingSettings.model_construct(model=model)
    postmortem = IncidentPostmortemSettings.model_construct(calendar_id="retro@group.calendar.google.com")
    holidays = CanadaHolidaysSettings.model_construct(
        tenant=CanadaHolidaysTenant.model_construct(base_url="https://canada-holidays.ca/api/v1")
    )
    monkeypatch.setattr(host, "built_slices", lambda: (settings, writing, postmortem, holidays))
    pm = pluggy.PluginManager(PLUGIN_NAMESPACE)
    pm.add_hookspecs(FeatureLifecycleSpecs)
    pm.register(plugin, name="incident.postmortem")
    resolve_requirements(pm, structlog.get_logger(), _AllSystems())


@pytest.mark.parametrize(
    ("configured", "key"),
    [
        pytest.param({"folder_id": "", "report_template_id": "T0TEMPLATE"}, "incident_core.folder_id", id="folder"),
        pytest.param({"folder_id": "F0INCIDENTS", "report_template_id": ""}, "incident_core.report_template_id", id="template"),
    ],
)
def test_an_empty_document_id_stops_boot_with_one_event_naming_the_key(
    monkeypatch: pytest.MonkeyPatch, configured: dict[str, str], key: str
) -> None:
    with capture_logs() as events, pytest.raises(PluginRequirementsUnmetError) as raised:
        _boot(monkeypatch, IncidentCoreSettings(**configured))

    failures = [event for event in events if event["event"] == "plugin_boot_failed"]
    assert [(event["plugin"], event["setting"], event["log_level"]) for event in failures] == [
        ("incident.postmortem", key, "critical")
    ]
    assert [failure.setting for failure in raised.value.failures] == [key]
    assert all(value not in str(failures) for value in configured.values() if value)


def test_both_document_ids_set_boot_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    with capture_logs() as events:
        _boot(monkeypatch, IncidentCoreSettings(folder_id="F0INCIDENTS", report_template_id="T0TEMPLATE"))

    assert [event for event in events if event["event"] == "plugin_boot_failed"] == []


def test_an_unset_ai_writing_model_does_not_stop_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no [ai_writing] model the plugin still boots: the draft is optional and declares nothing for it."""
    with capture_logs() as events:
        _boot(monkeypatch, IncidentCoreSettings(folder_id="F0INCIDENTS", report_template_id="T0TEMPLATE"), model="")

    assert [event for event in events if event["event"] == "plugin_boot_failed"] == []
