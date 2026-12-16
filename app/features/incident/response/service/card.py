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

``CardProjector.refresh`` keeps every card current after a change: it renders each
active chat binding's card from the record, edits it in place, then reads the record
again (a strongly consistent read, decisions/cloud-portability.md contract 4) and
repeats while what the card shows would differ, at most ``refresh_attempts`` times,
so changes made at the same time settle on the newest record. A card someone deleted
is posted again under its own claim (the replaced message's id is the claim's last
part) and stored by compare-and-set on that id; a conversation archived or frozen is
left as it is. Refresh never fails the change that called it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import structlog

from contracts.coordination import ClaimResult
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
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
        refresh_attempts: The most renders one refresh makes of each card before it stops converging.
    """

    incidents: IncidentStore
    conversations: IncidentConversation
    claims: Claims
    renderer: CardRenderer
    languages: LanguagePolicy
    lookup_messages: int
    refresh_attempts: int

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
        return await self._claimed_post(incident, binding, replacing=None)

    async def refresh(self, incident: Incident) -> OperationResult[MessageReference | None]:
        """Rebuild every active card of ``incident`` from the record until it shows the newest one.

        Each attempt lists the bindings again (an archived one is left as last
        rendered), edits each card whose content would change, then reads the record
        again; it stops once the record read shows what was rendered, or after
        ``refresh_attempts`` attempts, which is logged and left to the next change.

        Returns:
            The primary binding's card after the refresh, to thread the change's notice
            under; ``None`` when there is no card or it could not be posted again. A
            failed binding listing is returned as it is.
        """
        log = logger.bind(incident_id=incident.id)
        current = incident
        shown: dict[str, IncidentCard] = {}
        held: dict[str, MessageReference | None] = {}
        primary: MessageReference | None = None
        for _ in range(self.refresh_attempts):
            listed = await self.incidents.list_bindings(current.id)
            if not listed.is_success or listed.data is None:
                log.warning("incident_card_refresh_bindings_failed", error_code=listed.error_code)
                return _failed(listed)
            carded = [(binding, binding.card) for binding in listed.data if _active_chat(binding) and binding.card is not None]
            if not carded:
                return OperationResult.success(None)
            view = IncidentCard.of(current)
            for binding, card in carded:
                place = _place(binding)
                if shown.get(place) != view:
                    held[place] = await self._render_into(current, binding, card, view)
                    shown[place] = view
                if binding.primary:
                    primary = held.get(place, card)
            reread = await self.incidents.get(current.id)
            if not reread.is_success or reread.data is None:
                log.warning("incident_card_refresh_reread_failed", error_code=reread.error_code)
                return OperationResult.success(primary)
            if IncidentCard.of(reread.data) == view:
                return OperationResult.success(primary)
            current = reread.data
        log.warning("incident_card_refresh_unsettled", attempts=self.refresh_attempts)
        return OperationResult.success(primary)

    async def _render_into(
        self, incident: Incident, binding: IncidentBinding, card: MessageReference, view: IncidentCard
    ) -> MessageReference | None:
        """Edit ``binding``'s ``card`` to show ``view``; a deleted card is posted again, an unwritable one left as is.

        Returns the card the binding holds afterwards, ``None`` when a deleted card could not be posted again.
        """
        log = logger.bind(incident_id=incident.id, message_id=card.message_id)
        conversation = _conversation_of(binding)
        rendered = self.renderer.render(view, self._shared_languages(conversation))
        updated = await self.conversations.update(card, rendered.text, blocks=rendered.blocks)
        if updated.is_success:
            return card
        if updated.status is OperationStatus.NOT_FOUND:
            log.info("incident_card_gone", error_code=updated.error_code)
            reposted = await self._claimed_post(incident, binding, replacing=card)
            return reposted.data if reposted.is_success else None
        if updated.error_code == ErrorCode.CONVERSATION_NOT_WRITABLE:
            log.info("incident_card_not_writable")
        else:
            log.warning("incident_card_update_failed", error_code=updated.error_code)
        return card

    async def _claimed_post(
        self, incident: Incident, binding: IncidentBinding, *, replacing: MessageReference | None
    ) -> OperationResult[MessageReference | None]:
        """Post ``binding``'s card under its claim, the first one or the one replacing a deleted card."""
        key = card_claim_key(binding, replacing=replacing)
        claimed = await self.claims.claim(key)
        if claimed.result is not ClaimResult.NEW or claimed.claim_token is None:
            return OperationResult.transient_error("This incident's card is being posted")
        try:
            posted = await self._post(incident, binding, replacing=replacing)
        except BaseException:
            await self.claims.release(key, claimed.claim_token)
            raise
        if posted.is_success and posted.data is not None:
            await self.claims.complete(key, {"message_id": posted.data.message_id}, claimed.claim_token)
        else:
            await self.claims.release(key, claimed.claim_token)
        return posted

    def _shared_languages(self, conversation: ConversationReference) -> tuple[str, ...]:
        return self.languages.shared_languages(
            system=conversation.system, tenant=conversation.tenant, conversation_id=conversation.vendor_id
        )

    async def _post(
        self, incident: Incident, binding: IncidentBinding, *, replacing: MessageReference | None
    ) -> OperationResult[MessageReference | None]:
        conversation = _conversation_of(binding)
        tag = MessageTag(CARD_TAG_KIND, incident.id)
        found = await self.conversations.find_own_message(conversation, tag, max_messages=self.lookup_messages)
        if not found.is_success:
            # A card an earlier run posted may be there unseen: post nothing, the next ensure looks again.
            logger.warning("incident_card_lookup_failed", incident_id=incident.id, error_code=found.error_code)
            return _failed(found)
        card = found.data
        if card is not None and replacing is not None and card.message_id == replacing.message_id:
            card = None
        recovered = card is not None
        if card is None:
            rendered = self.renderer.render(IncidentCard.of(incident), self._shared_languages(conversation))
            sent = await self.conversations.post(conversation, rendered.text, blocks=rendered.blocks, tag=tag)
            if not sent.is_success or sent.data is None:
                logger.warning("incident_card_post_failed", incident_id=incident.id, error_code=sent.error_code)
                return _failed(sent)
            card = sent.data
        pinned = await self.conversations.pin(card)
        if not pinned.is_success:
            logger.warning("incident_card_pin_failed", incident_id=incident.id, error_code=pinned.error_code)
        expected = replacing.message_id if replacing is not None else None
        stored = await self.incidents.set_binding_card(binding, card, expected_message_id=expected)
        if not stored.is_success:
            logger.warning("incident_card_store_failed", incident_id=incident.id, error_code=stored.error_code)
            return _failed(stored)
        logger.info(
            "incident_card_posted",
            incident_id=incident.id,
            message_id=card.message_id,
            recovered=recovered,
            replaced=replacing.message_id if replacing is not None else None,
        )
        return OperationResult.success(card)


def card_claim_key(binding: IncidentBinding, *, replacing: MessageReference | None = None) -> str:
    """The claim held while one binding's card is posted; a card replacing a deleted one claims under that card's id."""
    key = f"incident:card:{binding.incident_id}:{_place(binding)}"
    return key if replacing is None else f"{key}:{replacing.message_id}"


def _place(binding: IncidentBinding) -> str:
    return f"{binding.kind.value}#{binding.system.value}#{binding.tenant}#{binding.vendor_id}"


def _active_chat(binding: IncidentBinding) -> bool:
    return binding.kind is BindingKind.CHAT_CONVERSATION and binding.archived_at is None


def _conversation_of(binding: IncidentBinding) -> ConversationReference:
    return ConversationReference(system=binding.system, tenant=binding.tenant, vendor_id=binding.vendor_id)


def _active_binding(bindings: Sequence[IncidentBinding], conversation: ConversationReference) -> IncidentBinding | None:
    """The active chat binding of ``conversation``, if the incident has one."""
    return next(
        (
            binding
            for binding in bindings
            if _active_chat(binding)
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
