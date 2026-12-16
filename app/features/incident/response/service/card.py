"""The incident card: one message per bound conversation, built from the record, posted once and pinned.

decisions/incident-management.md (the incident card and the central modal): the card
is a projection of the record, one per active conversation bound to the incident, its
reference stored on that binding. ``IncidentCard`` is what the card shows, taken from
the record alone; a ``CardRenderer`` lays it out for a platform (Slack:
``entrypoints/slack_card.py``). ``CardProjector.ensure`` gives the incident's
conversation its card: a stored card is returned as it is; otherwise, under a claim
held while it works, the bot's own tagged card is looked for first (a post whose
answer was lost may have landed; when the lookup fails nothing is posted, since a late
card is better than a duplicate, and the next ensure looks again), posted only when
none is found, pinned (a failed
pin is logged, never fails the card) and stored on the binding by compare-and-set.
The claim completes only once the reference is stored, so a run that failed after
posting leaves the claim free and its retry recovers the posted card.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import structlog

from contracts.coordination import ClaimResult
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.operations import OperationResult
from features.incident.common.vocabulary import IncidentRole, IncidentStatus, Severity
from features.incident.core.api import (
    BindingKind,
    ConversationReference,
    Incident,
    IncidentBinding,
    IncidentConversation,
    IncidentStore,
    MessageReference,
    MessageTag,
)
from features.incident.response.interfaces import Claims

logger = structlog.get_logger()

CARD_TAG_KIND = "incident_card"
"""The tag kind the bot marks its incident cards with (Slack: the message metadata's event type)."""


@dataclass(frozen=True)
class IncidentCard:
    """What an incident card shows, taken from the record alone.

    Attributes:
        incident_id: The incident's id.
        title: The incident's title, as people wrote it.
        status: The incident's status.
        severity: Its severity; ``None`` while not rated.
        roles: The roles someone holds, in the vocabulary's order, each with its holder's account id.
        report_url: A link to the incident report; ``None`` without one.
        video_call_url: A link to the video call; ``None`` without one.
        source_alert: The alert message the incident was declared from; ``None`` without one.
    """

    incident_id: str
    title: str
    status: IncidentStatus
    severity: Severity | None
    roles: tuple[tuple[IncidentRole, str], ...]
    report_url: str | None
    video_call_url: str | None
    source_alert: MessageReference | None

    @classmethod
    def of(cls, incident: Incident) -> IncidentCard:
        """Build the card from ``incident``; unset roles and links are left out."""
        roles = tuple((role, holder) for role in IncidentRole if (holder := getattr(incident, role.value)))
        return cls(
            incident_id=incident.id,
            title=incident.title,
            status=incident.status,
            severity=incident.severity,
            roles=roles,
            report_url=incident.report.url if incident.report is not None else None,
            video_call_url=incident.video_call.url if incident.video_call is not None else None,
            source_alert=incident.source_alert,
        )


@dataclass(frozen=True)
class RenderedCard:
    """A card laid out for one platform: its notification text and its blocks."""

    text: str | MultilingualText
    blocks: tuple[Mapping[str, object], ...]


class CardRenderer(Protocol):
    """Lays an incident card out for one platform; the service chooses none of its words."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        """Render ``card`` with its labels in ``languages``, in order (decisions/languages.md)."""
        ...


@dataclass(frozen=True)
class CardProjector:
    """Gives an incident's bound conversation its card.

    Attributes:
        incidents: The store holding the incident's bindings and their card references.
        conversations: The chat platform the card is posted, pinned and looked for on.
        claims: One claim per binding's card while it is being posted.
        renderer: Lays the card out for the platform.
        languages: The languages of a message posted to a conversation.
        lookup_messages: The newest messages read when looking for the bot's own card.
    """

    incidents: IncidentStore
    conversations: IncidentConversation
    claims: Claims
    renderer: CardRenderer
    languages: LanguagePolicy
    lookup_messages: int

    async def ensure(self, incident: Incident) -> OperationResult[MessageReference | None]:
        """Return the card of ``incident``'s conversation, posting, pinning and storing it when there is none.

        Returns:
            The card's reference; ``None`` when the incident has no conversation or no
            active binding for it. A transient error while another run posts the same
            card; the failure of the read, post or store otherwise, with no reference stored.
        """
        conversation = incident.conversation
        if conversation is None:
            return OperationResult.success(None)
        listed = await self.incidents.list_bindings(incident.id)
        if not listed.is_success or listed.data is None:
            return _failed(listed)
        binding = _active_binding(listed.data, conversation)
        if binding is None:
            logger.warning("incident_card_no_binding", incident_id=incident.id, conversation_id=conversation.vendor_id)
            return OperationResult.success(None)
        if binding.card is not None:
            return OperationResult.success(binding.card)
        key = card_claim_key(binding)
        claimed = await self.claims.claim(key)
        if claimed.result is not ClaimResult.NEW or claimed.claim_token is None:
            return OperationResult.transient_error("This incident's card is being posted")
        try:
            posted = await self._post(incident, conversation, binding)
        except BaseException:
            await self.claims.release(key, claimed.claim_token)
            raise
        if posted.is_success and posted.data is not None:
            await self.claims.complete(key, {"message_id": posted.data.message_id}, claimed.claim_token)
        else:
            await self.claims.release(key, claimed.claim_token)
        return posted

    async def _post(
        self, incident: Incident, conversation: ConversationReference, binding: IncidentBinding
    ) -> OperationResult[MessageReference | None]:
        tag = MessageTag(CARD_TAG_KIND, incident.id)
        found = await self.conversations.find_own_message(conversation, tag, max_messages=self.lookup_messages)
        if not found.is_success:
            # A card an earlier run posted may be there unseen: post nothing, the next ensure looks again.
            logger.warning("incident_card_lookup_failed", incident_id=incident.id, error_code=found.error_code)
            return _failed(found)
        card = found.data
        recovered = card is not None
        if card is None:
            languages = self.languages.shared_languages(
                system=conversation.system, tenant=conversation.tenant, conversation_id=conversation.vendor_id
            )
            rendered = self.renderer.render(IncidentCard.of(incident), languages)
            sent = await self.conversations.post(conversation, rendered.text, blocks=rendered.blocks, tag=tag)
            if not sent.is_success or sent.data is None:
                logger.warning("incident_card_post_failed", incident_id=incident.id, error_code=sent.error_code)
                return _failed(sent)
            card = sent.data
        pinned = await self.conversations.pin(card)
        if not pinned.is_success:
            logger.warning("incident_card_pin_failed", incident_id=incident.id, error_code=pinned.error_code)
        stored = await self.incidents.set_binding_card(binding, card, expected_message_id=None)
        if not stored.is_success:
            logger.warning("incident_card_store_failed", incident_id=incident.id, error_code=stored.error_code)
            return _failed(stored)
        logger.info("incident_card_posted", incident_id=incident.id, message_id=card.message_id, recovered=recovered)
        return OperationResult.success(card)


def card_claim_key(binding: IncidentBinding) -> str:
    """The claim held while one binding's card is posted."""
    place = f"{binding.kind.value}#{binding.system.value}#{binding.tenant}#{binding.vendor_id}"
    return f"incident:card:{binding.incident_id}:{place}"


def _active_binding(bindings: Sequence[IncidentBinding], conversation: ConversationReference) -> IncidentBinding | None:
    """The active chat binding of ``conversation``, if the incident has one."""
    return next(
        (
            binding
            for binding in bindings
            if binding.kind is BindingKind.CHAT_CONVERSATION
            and binding.archived_at is None
            and (binding.system, binding.tenant, binding.vendor_id)
            == (conversation.system, conversation.tenant, conversation.vendor_id)
        ),
        None,
    )


def _failed(result: OperationResult[Any]) -> OperationResult[MessageReference | None]:
    return OperationResult.error(
        status=result.status,
        message=result.message or "The incident card could not be posted",
        error_code=result.error_code,
        retry_after=result.retry_after,
    )
