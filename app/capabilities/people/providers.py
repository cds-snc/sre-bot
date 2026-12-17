"""Builds the people store on the resolved records contract, the audit trail and the [people] settings, and its imports."""

from collections.abc import Mapping

import structlog

from capabilities.audit.api import build_audit_trail
from capabilities.directory.api import DirectoryProvider, get_directory_provider
from capabilities.people.adapters.slack import SlackWorkspace, SlackWorkspaceMembers, configured_workspace
from capabilities.people.domain import IdentityProvider, Platform, SsoEmailSource
from capabilities.people.interfaces import SlackMembers
from capabilities.people.service import IdentityImport, ImportPolicy, SlackAccountImport, SlackImportPolicy
from capabilities.people.settings import PeopleSettings, get_people_settings
from capabilities.people.store import RecordPeople, people_table
from contracts.records import RecordStore
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, WorkplaceSystem

logger = structlog.get_logger(__name__)

IDP_SYSTEMS: dict[IdentityProvider, WorkplaceSystem] = {IdentityProvider.GOOGLE: WorkplaceSystem.GOOGLE}
"""The workplace system whose configured tenant is each identity provider's tenant; an IdP absent here has none."""


def build_record_people(services: ServiceResolver) -> RecordPeople:
    """People over the registry's records contract, in the configured table."""
    settings = get_people_settings()
    return RecordPeople(
        services.get(RecordStore),
        people_table(settings.table_name),
        build_audit_trail(services),
        max_merge_hops=settings.max_merge_hops,
    )


def build_google_import(services: ServiceResolver, *, directory: DirectoryProvider | None = None) -> IdentityImport:
    """The Google Directory import of the configured Google tenant, on the configured directory unless one is given."""
    settings = get_people_settings()
    policy = ImportPolicy(
        idp=IdentityProvider.GOOGLE,
        tenant=services.get(ConfiguredSystems).tenants()[WorkplaceSystem.GOOGLE],
        non_human_org_units=settings.google_non_human_org_units,
        max_deactivations=settings.google_import_max_deactivations,
        max_identities=settings.google_import_max_identities,
    )
    return IdentityImport(build_record_people(services), directory or get_directory_provider(), policy)


def sso_email_source(
    settings: PeopleSettings, platform: Platform, tenant: str, tenants: Mapping[WorkplaceSystem, str]
) -> SsoEmailSource | None:
    """The configured sso_email source of the platform tenant, its IdP tenant taken from the configured systems.

    ``None`` when no entry names the tenant, or when the entry's IdP has no configured tenant: the
    rule then links nothing, and the entry is reported once per build.
    """
    entry = next((e for e in settings.sso_email_sources if e.platform is platform and e.tenant == tenant), None)
    if entry is None:
        return None
    system = IDP_SYSTEMS.get(entry.idp)
    idp_tenant = tenants.get(system) if system is not None else None
    if not idp_tenant:
        logger.warning("people_sso_email_source_ignored", platform=platform.value, idp=entry.idp.value, reason="no_idp_tenant")
        return None
    return SsoEmailSource(
        platform=platform,
        tenant=tenant,
        idp=entry.idp,
        idp_tenant=idp_tenant,
        allowed_domains=frozenset(entry.allowed_domains),
        confirmed_on=entry.confirmed_on,
    )


def build_slack_import(
    services: ServiceResolver, *, members: SlackMembers | None = None, workspace: SlackWorkspace | None = None
) -> SlackAccountImport | None:
    """The Slack account import of the configured workspace; ``None`` when no Slack workspace is configured.

    ``members`` replaces the bot's ``users.list`` listing and ``workspace`` the [slack.tenant] entry.
    """
    settings = get_people_settings()
    tenants = services.get(ConfiguredSystems).tenants()
    tenant = tenants.get(WorkplaceSystem.SLACK)
    workspace = workspace or configured_workspace()
    if not tenant or workspace is None:
        return None
    policy = SlackImportPolicy(
        tenant=tenant,
        team_id=workspace.team_id,
        enterprise_id=workspace.enterprise_id,
        source=sso_email_source(settings, Platform.SLACK, tenant, tenants),
        max_deactivations=settings.slack_import_max_deactivations,
        max_accounts=settings.slack_import_max_accounts,
        max_identities=settings.google_import_max_identities,
        reconfirm_days=settings.sso_email_reconfirm_days,
    )
    return SlackAccountImport(build_record_people(services), members or SlackWorkspaceMembers(), policy)
