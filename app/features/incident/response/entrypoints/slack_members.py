"""Slack entry point for ``/sre incident members`` and its modal (decisions/incident-coordination.md, Members).

The command, run in an incident's conversation, opens a modal private to the caller: the people
who are members through a role, read-only, and the members added by hand. For a holder of a role in
``[incident_response] member_change_roles``, or the declarer when nobody holds one, the members
added by hand are a user picker; anyone else sees them as a list and no submit button. The modal
keeps the accounts it showed in its private metadata, so a submission adds and removes only what
this person changed, never what another one changed meanwhile.

The submission acks first (the view closes), then ``change_members`` re-checks who may change members
and writes each change; what was refused, and a private conversation that could not be brought in
line, are told to the submitter privately. While ``members_enabled`` is off the command answers so
privately. Handlers open one service scope and run the service in one event loop (``asyncio.run``,
the sync Bolt edge). Every string goes through the ``incident_response`` catalogue, in the invoker's
reply languages (decisions/languages.md).
"""

import asyncio
import json
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog

from capabilities.audit.api import AuditCaller, AuditSurface, AuditTrail
from capabilities.people.api import Account, People, PersonStatus, Platform
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.records import RecordStore
from contracts.security import slack_actor_reference
from contracts.services import ServiceScopeOpener
from contracts.slack.models import CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import (
    ConversationReference,
    IncidentStore,
    MemberStore,
    build_incident_store,
    build_member_store,
    check_incident_role,
    find_incident_for_conversation,
)
from features.incident.core.api import translate as t
from features.incident.response import providers
from features.incident.response.entrypoints.scope import language_policy
from features.incident.response.service.members import (
    MemberChangeRequest,
    MemberPolicy,
    MembersChange,
    PickOutcome,
    change_members,
    role_accounts,
)
from features.incident.response.service.status import StageOutcome

logger = structlog.get_logger()

MEMBERS_DOMAIN = "incident_response.members"
MEMBERS_CALLBACK_ID = "incident.response.members"
MEMBERS_BLOCK_ID = "incident.response.members.added"
MEMBERS_ACTION_ID = "incident.response.members.select"

_CHANNEL_NAME_PREFIXES = ("incident-", "dev-")
# Outcomes the submitter is told about; an addition or removal that simply happened is not.
_TOLD = frozenset(
    {
        PickOutcome.UNLINKED,
        PickOutcome.INACTIVE,
        PickOutcome.HOLDS_ROLE,
        PickOutcome.REMOVED_KEEPS_ROLE,
        PickOutcome.LIMIT,
        PickOutcome.FAILED,
    }
)


@dataclass(frozen=True)
class _Members:
    """What one handler works with, built in its service scope."""

    incidents: IncidentStore
    conversation: ConversationReference
    people: People
    store: MemberStore
    audit: AuditTrail
    policy: MemberPolicy


@dataclass(frozen=True)
class _Shown:
    """What the modal shows: the role holders' accounts by role key, the added members' accounts, and whether the caller may edit."""

    roles: Mapping[str, str]
    added: tuple[str, ...]
    editable: bool


def register_members(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register ``/sre incident members`` and the members modal's submission.

    Args:
        registrar: Slack command registrar.
        scopes: Opens the service scope the stores are built in.
    """

    def _dispatch(payload: CommandPayload) -> CommandResponse:
        return handle_members_command(payload, registrar.reply, scopes)

    def _submit(ack: Callable[..., Any], body: dict[str, Any], client: Any) -> None:
        handle_members_submission(ack, body, client, scopes)

    registrar.register_command(
        command="members",
        handler=_dispatch,
        parent="sre.incident",
        description="See and change who may read this security incident",
        description_key=f"{MEMBERS_DOMAIN}.description",
        usage_hint="",
        examples=[""],
        example_keys=[f"{MEMBERS_DOMAIN}.examples.default"],
    )
    registrar.register_view_submission(MEMBERS_CALLBACK_ID, _submit)


@contextmanager
def members_scope(scopes: ServiceScopeOpener, channel_id: str) -> Generator[_Members]:
    """Open one service scope; yield the incident and member stores, people, the audit trail and the member policy in it."""
    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        records = services.get(RecordStore)
        settings = get_incident_core_settings()
        tenant = systems.tenants()[WorkplaceSystem.SLACK]
        yield _Members(
            incidents=build_incident_store(records, systems, settings),
            conversation=ConversationReference(system=WorkplaceSystem.SLACK, tenant=tenant, vendor_id=channel_id),
            people=providers.people(services),
            store=build_member_store(records, settings),
            audit=providers.audit_trail(services),
            policy=providers.member_policy(tenant),
        )


def handle_members_command(payload: CommandPayload, reply: SlackReplySender, scopes: ServiceScopeOpener) -> CommandResponse:
    """Handle ``/sre incident members`` by opening the members modal on the channel's incident.

    Returns:
        An empty ephemeral response once the modal opened; a localized private notice while members
        are off, when there is no trigger id or channel, the channel is no incident, or the view
        could not open.
    """
    languages = language_policy(scopes).reply_languages(payload.user_locale)
    log = logger.bind(command="incident_members", user_id=payload.user_id, channel_id=payload.channel_id)
    trigger_id = str(payload.platform_metadata.get("trigger_id", ""))
    if not trigger_id or not payload.channel_id:
        log.warning("incident_members_no_trigger_or_channel")
        return _reply(_render(languages, "open_failed"))

    with members_scope(scopes, payload.channel_id) as members:
        if not members.policy.enabled:
            return _reply(_render(languages, "disabled"))
        shown = asyncio.run(_shown(members, payload.user_id))
    if not shown.is_success or shown.data is None:
        log.warning("incident_members_refused", operation_status=shown.status.value, error_code=shown.error_code)
        return _reply(_refusal(shown, languages, members.policy))

    channel_name = str(payload.platform_metadata.get("channel_name") or payload.channel_id)
    view = build_members_view(shown.data, languages[0], payload.channel_id, channel_name, members.policy)
    opened = reply.open_view(trigger_id=trigger_id, view=view)
    if not opened.is_success:
        log.warning("incident_members_open_failed", error=opened.message, error_code=opened.error_code)
        return _reply(_render(languages, "open_failed"))
    return CommandResponse(message="", ephemeral=True)


def handle_members_submission(ack: Callable[..., Any], body: dict[str, Any], client: Any, scopes: ServiceScopeOpener) -> None:
    """Handle the members modal's submission: add and remove what this person changed, then tell them what was refused."""
    ack()
    view = body.get("view") or {}
    metadata = _parse_metadata(view.get("private_metadata"))
    locale = metadata.get("locale")
    languages = language_policy(scopes).reply_languages(str(locale) if locale else None)
    channel_id = str(metadata.get("channel_id", ""))
    user = body.get("user") or {}
    user_id = str(user.get("id", ""))
    team_id = str(user.get("team_id", ""))
    log = logger.bind(operation="incident_members_submission", user_id=user_id, channel_id=channel_id)
    if not channel_id or not user_id or not team_id:
        log.warning("incident_members_submission_incomplete")
        return

    shown = tuple(str(user_id) for user_id in metadata.get("shown") or ())
    selected = _selected(view)
    caller = AuditCaller(actor=slack_actor_reference(team_id=team_id, user_id=user_id), surface=AuditSurface.CHAT)
    with members_scope(scopes, channel_id) as members:
        request = MemberChangeRequest(
            conversation=members.conversation,
            by=user_id,
            add=tuple(account for account in selected if account not in shown),
            remove=tuple(account for account in shown if account not in selected),
            at=datetime.now(UTC),
        )
        result = asyncio.run(
            change_members(
                caller,
                request,
                incidents=members.incidents,
                people=members.people,
                store=members.store,
                conversations=providers.incident_conversation(),
                audit=members.audit,
                policy=members.policy,
            )
        )
    if not result.is_success or result.data is None:
        log.warning("incident_members_change_refused", operation_status=result.status.value, error_code=result.error_code)
        notice = _refusal(result, languages, members.policy)
    else:
        notice = _outcome(result.data, languages, members.policy)
    if notice:
        _tell_submitter(client, channel_id, user_id, notice, log)


def build_members_view(shown: _Shown, locale: str, channel_id: str, channel_name: str, policy: MemberPolicy) -> dict[str, Any]:
    """Build the members modal: the role holders read-only, then the members added by hand, editable or listed."""
    name = channel_name
    for prefix in _CHANNEL_NAME_PREFIXES:
        name = name.removeprefix(prefix)
    role_lines = [
        _t("role_line", locale, role=_role_label(key, locale), user=f"<@{account}>") for key, account in shown.roles.items()
    ]
    blocks: list[dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": _t("modal.header", locale, name=name)}},
        {"type": "section", "text": {"type": "mrkdwn", "text": _t("roles_heading", locale)}},
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(role_lines) or _t("no_roles", locale)}},
        {"type": "divider"},
    ]
    if shown.editable:
        element: dict[str, Any] = {
            "type": "multi_users_select",
            "action_id": MEMBERS_ACTION_ID,
            "placeholder": {"type": "plain_text", "text": _t("placeholder", locale)},
            "max_selected_items": policy.max_added,
        }
        if shown.added:
            element["initial_users"] = list(shown.added)
        blocks.append(
            {
                "type": "input",
                "block_id": MEMBERS_BLOCK_ID,
                "optional": True,
                "element": element,
                "label": {"type": "plain_text", "text": _t("added_label", locale)},
                "hint": {"type": "plain_text", "text": _t("added_hint", locale)},
            }
        )
    else:
        listed = "\n".join(f"<@{account}>" for account in shown.added) or _t("added_none", locale)
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"{_t('added_heading', locale)}\n{listed}"}})
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": _read_only(locale, policy)}]})
    view: dict[str, Any] = {
        "type": "modal",
        "callback_id": MEMBERS_CALLBACK_ID,
        "title": {"type": "plain_text", "text": _t("modal.title", locale)},
        "private_metadata": json.dumps({"channel_id": channel_id, "locale": locale, "shown": list(shown.added)}),
        "blocks": blocks,
    }
    if shown.editable:
        view["submit"] = {"type": "plain_text", "text": _t("modal.submit", locale)}
    return view


async def _shown(members: _Members, user_id: str) -> OperationResult[_Shown]:
    """The channel's incident's role holders and added members as Slack accounts, and whether ``user_id`` may edit them."""
    found = await find_incident_for_conversation(members.incidents, members.conversation)
    if not found.is_success or found.data is None:
        return _carry(found)
    incident = found.data
    stored = await members.store.list_for_incident(incident.id)
    if stored.data is None:
        return _carry(stored)
    added: list[str] = []
    for member in stored.data:
        added.extend(await _slack_accounts(members, member.person_id))
    editable = check_incident_role(incident, user_id, members.policy.change_roles).is_success
    return OperationResult.success(_Shown(roles=role_accounts(incident), added=tuple(dict.fromkeys(added)), editable=editable))


async def _slack_accounts(members: _Members, person_id: str) -> list[str]:
    """The person's Slack accounts in the configured tenant; an inactive person or a failed read shows none."""
    person = await members.people.get_person(person_id)
    if person.data is None or person.data.status is not PersonStatus.ACTIVE:
        return []
    links = await members.people.links(person_id)
    return [
        link.target.account_id
        for link in links.data or ()
        if isinstance(link.target, Account)
        and link.target.platform == Platform.SLACK.value
        and link.target.tenant == members.policy.slack_tenant
    ]


def _selected(view: Mapping[str, Any]) -> tuple[str, ...]:
    values = (view.get("state") or {}).get("values") or {}
    picked = (values.get(MEMBERS_BLOCK_ID) or {}).get(MEMBERS_ACTION_ID) or {}
    return tuple(str(user_id) for user_id in picked.get("selected_users") or ())


def _outcome(change: MembersChange, languages: Sequence[str], policy: MemberPolicy) -> str:
    """The private lines for each pick that was not simply done, and for a conversation that could not follow."""
    lines = [
        line
        for pick in change.picks
        if pick.outcome in _TOLD
        for line in _lines(languages, f"pick.{pick.outcome.value}", user=f"<@{pick.user_id}>", max=str(policy.max_added))
    ]
    if change.conversation.outcome is StageOutcome.FAILED:
        lines.extend(_lines(languages, "channel_failed"))
    return "\n".join(lines)


def _refusal(result: OperationResult[Any], languages: Sequence[str], policy: MemberPolicy) -> str:
    match result.error_code:
        case ErrorCode.FEATURE_DISABLED:
            return _render(languages, "disabled")
        case ErrorCode.NOT_AN_INCIDENT:
            return _render(languages, "not_an_incident")
        case ErrorCode.AMBIGUOUS_INCIDENT_CONVERSATION:
            return _render(languages, "ambiguous")
        case ErrorCode.INCIDENT_RECORD_UNREADABLE:
            return _render(languages, "unreadable")
        case ErrorCode.INCIDENT_ROLE_REQUIRED:
            return "\n".join(_t("role_required", language, roles=_roles(language, policy)) for language in languages)
        case ErrorCode.PERSON_NOT_LINKED:
            return _render(languages, "not_linked")
    return _render(languages, "unavailable")


def _read_only(locale: str, policy: MemberPolicy) -> str:
    return _t("read_only", locale, roles=_roles(locale, policy))


def _roles(locale: str, policy: MemberPolicy) -> str:
    return ", ".join(t(f"incident_response.roles.name.{role.value}", locale, role.value) for role in policy.change_roles)


def _role_label(key: str, locale: str) -> str:
    if key in {role.value for role in IncidentRole}:
        return t(f"incident_response.roles.label.{key}", locale, key)
    return _t("declarer", locale)


def _carry[T](result: OperationResult[Any]) -> OperationResult[T]:
    return OperationResult.error(
        status=result.status, message=result.message or "", error_code=result.error_code, retry_after=result.retry_after
    )


def _parse_metadata(raw: Any) -> dict[str, Any]:
    try:
        parsed = json.loads(raw) if raw else {}
    except TypeError, ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _tell_submitter(client: Any, channel_id: str, user_id: str, text: str, log: structlog.stdlib.BoundLogger) -> None:
    try:
        client.chat_postEphemeral(channel=channel_id, user=user_id, text=text)
    except Exception:
        log.exception("incident_members_notice_failed")


def _lines(languages: Sequence[str], key: str, **variables: str) -> list[str]:
    return [_t(key, language, **variables) for language in languages]


def _render(languages: Sequence[str], key: str) -> str:
    """Translate ``key`` in each reply language, one line each, for a private reply."""
    return "\n".join(_lines(languages, key))


def _t(key: str, locale: str, **variables: str) -> str:
    """Translate ``key`` of the members catalogue; the key itself is the neutral fallback (decisions/i18n.md)."""
    full_key = f"{MEMBERS_DOMAIN}.{key}"
    return t(full_key, locale, full_key, **variables)


def _reply(message: str) -> CommandResponse:
    return CommandResponse(message=message, ephemeral=True)
