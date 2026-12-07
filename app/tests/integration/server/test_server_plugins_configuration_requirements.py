"""Configuration check: the checked-in production and local files satisfy every enabled plugin's declarations.

For each environment the real base file and environment file are installed, the
plugin switches they set are read (the pytest-env pins, the scheduler pin and every
environment name the settings declare are removed first, and the working directory
holds no ``.env``), the feature slices the configuration phase builds before plugin
boot are built (the [incident_core], [incident_response], [incident_postmortem] and
[canada_holidays] slices; a feature requirement resolves only against a built slice), the enabled plugins are loaded on a fresh plugin manager with
the disabled names blocked, and only ``register_requirements`` is fired. Each declaration
must resolve against the configured-systems read and the validated slices. Secrets get
placeholder values only here, and only for the environment-only names the environment
is known to supply, derived from the settings classes' ``env_only`` declarations:
production supplies the names in ``terraform/ssm.tf``, local the names whose declared
source is a Codespaces secret. A requirement on a secret nothing supplies must fail.
The check cannot see the values held in SSM or in Codespaces. The new-incident
policy must also resolve against each environment's configured systems, as the
incident.response warmup resolves it at boot.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pluggy
import pytest
import structlog

from bin.audit_env_coverage import terraform_parameters
from bin.generate_env_example import EnvName, collect
from capabilities.ai_writing.settings import get_ai_writing_settings
from contracts.configuration import ConfigurationError, install_configuration_files
from contracts.plugins.hookspecs import FeatureLifecycleSpecs
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from contracts.plugins.requirements import Requirement
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import resolve_new_incident_system
from features.incident.postmortem.settings import get_incident_postmortem_settings
from features.incident.response.settings import get_incident_response_settings
from integrations.canada_holidays.settings import get_canada_holidays_settings
from integrations.google_workspace.settings import get_google_workspace_settings
from integrations.openai.settings import get_openai_settings
from integrations.opsgenie.settings import get_opsgenie_settings
from integrations.slack.settings import get_slack_settings
from server.configuration import load_configuration_files
from server.configured_systems import read_configured_systems
from server.plugins.manager import load_plugins
from server.plugins.requirements import declared_requirements, unmet_requirements
from server.plugins.settings import get_plugins_settings
from tests.factories.google_service_account import CLIENT_EMAIL, service_account_key

pytestmark = pytest.mark.integration

PLACEHOLDER = "placeholder-value"
SETTINGS_GETTERS = (
    get_plugins_settings,
    get_slack_settings,
    get_google_workspace_settings,
    get_openai_settings,
    get_opsgenie_settings,
    get_incident_core_settings,
    get_incident_response_settings,
    get_incident_postmortem_settings,
    get_canada_holidays_settings,
    get_ai_writing_settings,
)
# The slices server/configuration/host_configuration.py builds before plugin boot that a feature requirement reads.
FEATURE_SLICE_GETTERS = (
    get_incident_core_settings,
    get_incident_response_settings,
    get_incident_postmortem_settings,
    get_canada_holidays_settings,
    get_ai_writing_settings,
)
PLUGIN_AREAS = ("INCIDENT_RESPONSE", "CLOUD_OPERATIONS", "PLATFORM_ACCESS", "WORKPLACE_UTILITIES")


@pytest.fixture(autouse=True)
def _clean_settings_caches() -> Iterator[None]:
    for getter in SETTINGS_GETTERS:
        getter.cache_clear()
    yield
    for getter in SETTINGS_GETTERS:
        getter.cache_clear()


# The Google tenant's values are shape-checked at boot: the key must parse, the email must be
# the key's account, and the audience must be a provider audience. Every other secret is opaque.
_SHAPED = {
    "GOOGLE_WORKSPACE__TENANT__SERVICE_ACCOUNT_KEY": service_account_key(),
    "GOOGLE_WORKSPACE__TENANT__SERVICE_ACCOUNT_EMAIL": CLIENT_EMAIL,
    "GOOGLE_WORKSPACE__TENANT__FEDERATION_AUDIENCE": (
        "//iam.googleapis.com/projects/123456789012/locations/global/workloadIdentityPools/sre-bot/providers/aws-ecs"
    ),
}


def _placeholder(name: str) -> str:
    return _SHAPED.get(name, PLACEHOLDER)


def _problems(
    environment: str, supplied: set[str], entries: list[EnvName], monkeypatch: pytest.MonkeyPatch, workdir: Path
) -> list[str]:
    """Return what is wrong with the environment's files, given the environment names its secrets come from."""
    monkeypatch.chdir(workdir)
    for area in PLUGIN_AREAS:
        monkeypatch.delenv(f"PLUGINS__{area}", raising=False)
    monkeypatch.delenv("SCHEDULER__ENABLED", raising=False)
    for entry in entries:
        monkeypatch.delenv(entry.name, raising=False)
    for entry in entries:
        if entry.name in supplied:
            monkeypatch.setenv(entry.name, _placeholder(entry.name))
    monkeypatch.setenv("ENVIRONMENT", environment)
    install_configuration_files(load_configuration_files(environment))
    for build in FEATURE_SLICE_GETTERS:
        build()

    logger = structlog.get_logger()
    pm = pluggy.PluginManager(PLUGIN_NAMESPACE)
    pm.add_hookspecs(FeatureLifecycleSpecs)
    load_plugins(pm, get_plugins_settings().disabled(), logger)
    declared = declared_requirements(pm, logger)

    problems: list[str] = []
    known = {entry.name for entry in entries}
    for plugin, requirements in declared.items():
        problems += _unsupplied_secrets(plugin, requirements, known, supplied)
    try:
        failures = unmet_requirements(declared, read_configured_systems())
    except (ConfigurationError, ValueError) as error:
        return [*problems, f"settings do not validate: {error}"]
    return [*problems, *(f"{failure.plugin} requires {failure.setting}, which does not resolve" for failure in failures)]


def _unsupplied_secrets(plugin: str, requirements: tuple[Requirement, ...], known: set[str], supplied: set[str]) -> list[str]:
    names = ((requirement, requirement.setting.upper().replace(".", "__")) for requirement in requirements)
    return [
        f"{plugin} requires {requirement.setting}, an environment-only secret ({name}) no source supplies"
        for requirement, name in names
        if name in known and name not in supplied
    ]


def test_production_files_satisfy_every_enabled_plugin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entries, _ = collect()
    supplied = {entry.name for entry in entries} & terraform_parameters()

    assert _problems("production", supplied, entries, monkeypatch, tmp_path) == []


def test_local_files_satisfy_every_enabled_plugin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entries, _ = collect()
    supplied = {entry.name for entry in entries if entry.source == "codespaces"}

    assert _problems("local", supplied, entries, monkeypatch, tmp_path) == []


def test_production_fails_when_a_required_secret_is_not_in_the_parameter_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    entries, _ = collect()
    supplied = ({entry.name for entry in entries} & terraform_parameters()) - {"SLACK__USER_TOKEN"}

    problems = _problems("production", supplied, entries, monkeypatch, tmp_path)

    assert any("oncall_sync requires slack.user_token" in problem for problem in problems)


@pytest.mark.parametrize("name", ["INCIDENT_CORE__FOLDER_ID", "INCIDENT_CORE__REPORT_TEMPLATE_ID"])
def test_production_fails_when_an_incident_document_id_is_not_in_the_parameter_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    """scribe requires its own [incident_core] ids; the check reads them through the slice the configuration phase built."""
    entries, _ = collect()
    supplied = ({entry.name for entry in entries} & terraform_parameters()) - {name}

    problems = _problems("production", supplied, entries, monkeypatch, tmp_path)

    setting = name.lower().replace("__", ".")
    assert f"incident.scribe requires {setting}, which does not resolve" in problems


def test_local_fails_when_a_required_secret_has_no_codespaces_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entries, _ = collect()
    supplied = {entry.name for entry in entries if entry.source == "codespaces"} - {"SLACK__USER_TOKEN"}

    problems = _problems("local", supplied, entries, monkeypatch, tmp_path)

    assert any("oncall_sync requires slack.user_token" in problem for problem in problems)


def test_the_check_does_not_leave_its_environment_behind(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entries, _ = collect()
    _problems("local", set(), entries, monkeypatch, tmp_path)
    monkeypatch.undo()

    assert os.environ.get("ENVIRONMENT") == "ci"


def test_production_fails_when_the_handbook_id_is_not_in_the_parameter_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """incident.response requires its own [incident_response] handbook id, read through the built slice."""
    entries, _ = collect()
    supplied = ({entry.name for entry in entries} & terraform_parameters()) - {"INCIDENT_RESPONSE__HANDBOOK_ID"}

    problems = _problems("production", supplied, entries, monkeypatch, tmp_path)

    assert "incident.response requires incident_response.handbook_id, which does not resolve" in problems


def test_production_fails_when_the_retro_calendar_id_is_not_in_the_parameter_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """incident.postmortem requires its [incident_postmortem] calendar id, read through the built slice."""
    entries, _ = collect()
    supplied = ({entry.name for entry in entries} & terraform_parameters()) - {"INCIDENT_POSTMORTEM__CALENDAR_ID"}

    problems = _problems("production", supplied, entries, monkeypatch, tmp_path)

    assert "incident.postmortem requires incident_postmortem.calendar_id, which does not resolve" in problems


@pytest.mark.parametrize(
    ("environment", "source"),
    [pytest.param("production", "ssm", id="production"), pytest.param("local", "codespaces", id="local")],
)
def test_checked_in_files_resolve_the_new_incident_system_to_google(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, environment: str, source: str
) -> None:
    """Both environments configure Slack and Google, so each file must name the policy explicitly."""
    entries, _ = collect()
    if source == "ssm":
        supplied = {entry.name for entry in entries} & terraform_parameters()
    else:
        supplied = {entry.name for entry in entries if entry.source == "codespaces"}

    assert _problems(environment, supplied, entries, monkeypatch, tmp_path) == []
    systems = read_configured_systems()

    assert set(systems.tenants()) == {WorkplaceSystem.SLACK, WorkplaceSystem.GOOGLE}
    assert resolve_new_incident_system(get_incident_core_settings().new_incident_system, systems) is WorkplaceSystem.GOOGLE
