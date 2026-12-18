"""Builds the people store on the resolved records contract, the audit trail and the [people] settings, and its imports."""

from collections.abc import Mapping

import structlog

from capabilities.audit.api import build_audit_trail
from capabilities.directory.api import DirectoryProvider, get_directory_provider
from capabilities.people.adapters.slack import (
    SlackDirectMessages,
    SlackWorkspace,
    SlackWorkspaceMembers,
    configured_workspace,
)
from capabilities.people.domain import EmailKeyer, IdentityProvider, Platform, SsoEmailSource
from capabilities.people.interfaces import DirectMessages, SlackMembers
from capabilities.people.service import (
    BackstageCallerResolver,
    CallerLinkPolicy,
    IdentityImport,
    ImportPolicy,
    LinkNoticePolicy,
    LinkNoticeSender,
    NoticeWording,
    SlackAccountImport,
    SlackImportPolicy,
)
from capabilities.people.settings import ImportMode, LinkNoticeMode, PeopleSettings, get_people_settings
from capabilities.people.store.items import people_table
from capabilities.people.store.people import RecordPeople
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy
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
        keyer=email_keyer(settings),
    )


def email_keyer(settings: PeopleSettings) -> EmailKeyer | None:
    """The keyer over [people] email_key_secret; ``None`` while the secret is unset."""
    secret = settings.email_key_secret
    return EmailKeyer.from_secret(secret.get_secret_value()) if secret is not None else None


def build_google_import(services: ServiceResolver, *, directory: DirectoryProvider | None = None) -> IdentityImport:
    """The Google Directory import of the configured Google tenant, on the configured directory unless one is given."""
    settings = get_people_settings()
    policy = ImportPolicy(
        idp=IdentityProvider.GOOGLE,
        tenant=services.get(ConfiguredSystems).tenants()[WorkplaceSystem.GOOGLE],
        non_human_groups=settings.google_non_human_groups,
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
        notice=settings.link_notice_mode is LinkNoticeMode.APPLY,
    )
    return SlackAccountImport(build_record_people(services), members or SlackWorkspaceMembers(), policy)


def build_backstage_caller_resolver(services: ServiceResolver) -> BackstageCallerResolver:
    """The resolver of Backstage callers: the issuers' [[people.sso_email_sources]] entries and the retry window.

    ``apply`` is held to ``dry_run``, with a warning, while no Slack tenant is configured: a link made
    then would have no way to be told.
    """
    settings = get_people_settings()
    tenants = services.get(ConfiguredSystems).tenants()
    sources = {
        entry.tenant: source
        for entry in settings.sso_email_sources
        if entry.platform is Platform.BACKSTAGE
        and (source := sso_email_source(settings, Platform.BACKSTAGE, entry.tenant, tenants)) is not None
    }
    mode = settings.backstage_link_mode
    if mode is ImportMode.APPLY and not tenants.get(WorkplaceSystem.SLACK):
        # No Slack tenant means no link notice can be sent, so no link is made (decisions/people-and-accounts.md).
        logger.warning("people_backstage_link_held", reason="no_slack_tenant_for_link_notice", mode=ImportMode.DRY_RUN.value)
        mode = ImportMode.DRY_RUN
    policy = CallerLinkPolicy(
        mode=mode,
        sources=sources,
        reconfirm_days=settings.sso_email_reconfirm_days,
        retry_seconds=settings.caller_link_retry_seconds,
        retry_max_entries=settings.caller_link_retry_max_entries,
        notice=settings.link_notice_mode is LinkNoticeMode.APPLY,
    )
    return BackstageCallerResolver(build_record_people(services), policy)


def build_link_notice_sender(services: ServiceResolver, *, messages: DirectMessages | None = None) -> LinkNoticeSender | None:
    """The link notice sender for the configured Slack tenant; ``None`` when no Slack tenant is configured.

    ``messages`` replaces the bot's Slack direct messages.
    """
    settings = get_people_settings()
    tenant = services.get(ConfiguredSystems).tenants().get(WorkplaceSystem.SLACK)
    if not tenant:
        return None
    wording = NoticeWording(
        services.get(Translator), services.get(LanguagePolicy).reply_languages, settings.link_notice_contact_channel
    )
    policy = LinkNoticePolicy(
        tenant=tenant, contact_channel=settings.link_notice_contact_channel, max_per_run=settings.link_notice_max_per_run
    )
    return LinkNoticeSender(build_record_people(services), messages or SlackDirectMessages(), wording, policy)
