"""Scheduled entry point of the incident list rebuild: one run in one service scope and one event loop.

Registered by the plugin module as a leased daily job. The service logs the one
report event per run and returns its failures; anything it does not classify
propagates to the scheduler's error boundary, which logs it once with the
traceback (decisions/reliability.md).
"""

import asyncio

from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems
from features.incident.common.settings import get_incident_core_settings
from features.incident.response import providers
from features.incident.response.service.list_rebuild import rebuild_incident_list


def run_list_rebuild(scopes: ServiceScopeOpener, *, apply: bool) -> None:
    """Run the rebuild once; ``apply`` writes the sheet, a dry run only reports."""
    with scopes.create_scope() as services:
        ports = providers.list_rebuild_ports(services.get(RecordStore), services.get(ConfiguredSystems))
        asyncio.run(rebuild_incident_list(ports, apply=apply, max_items=get_incident_core_settings().full_read_max_items))
