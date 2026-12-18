"""Behaviour tests for the link notice job: when the people plugin registers it and what one run logs.

Registration runs the plugin's hookimpl against a recording registry whose scopes resolve a fixed
service mapping (configured systems, the in-memory records store, the host
translator over the people catalogues and the configured language policy), with the settings set
through their environment names. A run uses the same scopes and the scripted Slack fake of
link_notice_fakes.py; structlog's capture shows the single report it logs holds counts, never a name
or a Slack id, and its level.
"""

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.people import plugin
from capabilities.people.api import Account, Identity, IdentityProvider, Profile
from capabilities.people.domain import Delivery, DeliveryFailure
from capabilities.people.entrypoints.link_notice_job import run_link_notices
from capabilities.people.providers import build_backstage_caller_resolver, build_record_people
from capabilities.people.settings import ImportMode, get_people_settings
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from infrastructure.i18n import get_translation_service
from infrastructure.records.in_memory import InMemoryRecordStore
from server.configured_systems import StaticConfiguredSystems
from server.i18n.translator import CatalogueTranslator
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.factories.services import FakeServiceScopeOpener
from tests.unit.capabilities.people.link_notice_fakes import CALLER, EVIDENCE, IMPORT, POLICY, TENANT, FakeSlack

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class _Registration:
    job_name: str
    every: timedelta
    lease_ttl: timedelta | None


def _scopes(tenants: dict[WorkplaceSystem, str] | None = None) -> FakeServiceScopeOpener:
    return FakeServiceScopeOpener(
        {
            ConfiguredSystems: StaticConfiguredSystems({WorkplaceSystem.SLACK: TENANT} if tenants is None else tenants),
            RecordStore: InMemoryRecordStore(),
            Translator: CatalogueTranslator(get_translation_service()),
            LanguagePolicy: POLICY,
        }
    )


class _Registry:
    def __init__(self, scopes: FakeServiceScopeOpener) -> None:
        self.registrations: list[_Registration] = []
        self._scopes = scopes

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._scopes

    def register_daily(self, **kwargs: Any) -> None:
        raise AssertionError(f"unexpected daily job {kwargs}")

    def register_interval(
        self,
        *,
        job_name: str,
        every: timedelta,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
        run_at_start: bool = False,
    ) -> None:
        assert not run_at_start
        self.registrations.append(_Registration(job_name, every, lease_ttl))


@pytest.fixture(autouse=True)
def _settings_and_catalogues(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A fresh [people] slice per test and the people catalogues loaded."""
    for name in ("PEOPLE__LINK_NOTICE_MODE", "PEOPLE__LINK_NOTICE_CONTACT_CHANNEL", "PEOPLE__BACKSTAGE_LINK_MODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PEOPLE__EMAIL_KEY_SECRET", "a-test-email-key-secret-of-32-chars!")
    get_people_settings.cache_clear()
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield
    reset_translation_service()
    get_people_settings.cache_clear()


def _notice_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PEOPLE__LINK_NOTICE_MODE", "apply")
    monkeypatch.setenv("PEOPLE__LINK_NOTICE_CONTACT_CHANNEL", "C0CONTACT")
    get_people_settings.cache_clear()


def _notice_jobs(registry: _Registry) -> list[_Registration]:
    return [r for r in registry.registrations if r.job_name == "people.link_notice"]


def test_the_default_mode_registers_no_link_notice_job() -> None:
    registry = _Registry(_scopes())

    plugin.register_background_jobs(registry)

    assert _notice_jobs(registry) == []


def test_apply_registers_one_leased_job_every_five_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    _notice_on(monkeypatch)
    registry = _Registry(_scopes())

    plugin.register_background_jobs(registry)

    assert _notice_jobs(registry) == [_Registration("people.link_notice", timedelta(seconds=300), timedelta(seconds=240))]


def test_without_a_slack_tenant_the_job_is_not_registered_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    _notice_on(monkeypatch)
    registry = _Registry(_scopes(tenants={WorkplaceSystem.GOOGLE: "C1"}))

    with capture_logs() as logs:
        plugin.register_background_jobs(registry)

    assert _notice_jobs(registry) == []
    (logged,) = [log for log in logs if log["event"] == "people_link_notice_not_registered"]
    assert (logged["reason"], logged["log_level"]) == ("no_slack_tenant", "warning")


async def _seed(scopes: FakeServiceScopeOpener) -> None:
    with scopes.create_scope() as services:
        people = build_record_people(services)
        identity = Identity(IdentityProvider.GOOGLE, "C0123abc", "1048576")
        created = await people.create_person(CALLER, identity, Profile(display_name="Alice Martin"))
        assert created.data is not None
        account = Account.slack(TENANT, "U0ALICE")
        await people.create_account_claim(account)
        await people.link_sso_email(CALLER, created.data.id, account, EVIDENCE, notice=IMPORT)


def test_a_run_logs_one_report_of_counts_without_names_or_slack_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    _notice_on(monkeypatch)
    scopes = _scopes()
    asyncio.run(_seed(scopes))
    slack = FakeSlack()

    with capture_logs() as logs:
        run_link_notices(scopes, messages=slack)

    assert slack.told() == ["U0ALICE"]
    (report,) = [log for log in logs if log["event"] == "people_link_notice_run"]
    assert (report["listed"], report["sent"], report["log_level"]) == (1, 1, "info")
    values = " ".join(str(value) for value in report.values())
    assert "Alice" not in values and "U0ALICE" not in values


def test_a_fault_of_the_bots_token_logs_the_run_at_error_with_the_code(monkeypatch: pytest.MonkeyPatch) -> None:
    _notice_on(monkeypatch)
    scopes = _scopes()
    asyncio.run(_seed(scopes))
    slack = FakeSlack()
    slack.readers["U0ALICE"] = DeliveryFailure(Delivery.OPERATOR_FAULT, "invalid_auth")

    with capture_logs() as logs:
        run_link_notices(scopes, messages=slack)

    (report,) = [log for log in logs if log["event"] == "people_link_notice_run"]
    assert (report["stopped"], report["slack_error"], report["log_level"]) == ("operator_fault", "invalid_auth", "error")


def test_backstage_apply_without_a_slack_tenant_is_held_to_dry_run_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    _notice_on(monkeypatch)
    monkeypatch.setenv("PEOPLE__BACKSTAGE_LINK_MODE", "apply")
    get_people_settings.cache_clear()
    scopes = _scopes(tenants={WorkplaceSystem.GOOGLE: "C1"})

    with capture_logs() as logs, scopes.create_scope() as services:
        resolver = build_backstage_caller_resolver(services)

    assert resolver.mode is ImportMode.DRY_RUN
    (held,) = [log for log in logs if log["event"] == "people_backstage_link_held"]
    assert (held["reason"], held["log_level"]) == ("no_slack_tenant_for_link_notice", "warning")


def test_backstage_apply_with_a_slack_tenant_stays_apply(monkeypatch: pytest.MonkeyPatch) -> None:
    _notice_on(monkeypatch)
    monkeypatch.setenv("PEOPLE__BACKSTAGE_LINK_MODE", "apply")
    get_people_settings.cache_clear()

    with _scopes().create_scope() as services:
        resolver = build_backstage_caller_resolver(services)

    assert resolver.mode is ImportMode.APPLY
