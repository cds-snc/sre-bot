"""The response to one leak report: revoke the key, announce the outcome, each once.

GC Notify's revoke endpoint has no idempotency key, no read, and emails the key's owners on every
call, so each confirmed outcome and each announcement is a step recorded on the inbox item
(decisions/reliability.md). A retry, a takeover or a replay repeats no recorded step; an attempt
that ended before recording its step runs again. Nothing logged or returned holds the key.
"""

import structlog

from capabilities.webhooks.api import EventContext
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from features.notify_key_leak.domain import Announcement, Conversation, LeakReport, Outcome, Revocation, parse_report
from features.notify_key_leak.interfaces import KeyRevoker, OutcomeAnnouncer

logger = structlog.get_logger()

_CATALOGUE = "notify_key_leak"
_ELLIPSIS = "…"


class KeyLeakResponse:
    """Responds to one report; built per delivery from the scope's contracts."""

    def __init__(
        self,
        *,
        revoker: KeyRevoker,
        announcer: OutcomeAnnouncer,
        conversation: Conversation | None,
        languages: LanguagePolicy,
        translator: Translator,
        max_value_chars: int,
    ) -> None:
        self._revoker = revoker
        self._announcer = announcer
        self._conversation = conversation
        self._languages = languages
        self._translator = translator
        self._max_value_chars = max_value_chars

    async def respond(self, text: object, context: EventContext) -> OperationResult[None]:
        """Revoke the key reported in ``text`` and announce the outcome; what the inbox does next is the result."""
        report = parse_report(text) if isinstance(text, str) else None
        if report is None:
            logger.error("notify_key_leak_unreadable", item_id=context.item_id)
            announced = await self._announce_once(Outcome.UNREADABLE, None, context)
            if not announced.is_success:
                return announced
            return OperationResult.permanent_error("the leak report could not be read", ErrorCode.INVALID_RESPONSE)

        recorded = next((outcome for outcome in Revocation if outcome.value in context.steps), None)
        if recorded is None:
            revocation = await self._revoker.revoke(report)
            if not revocation.is_success or revocation.data is None:
                return await self._failed(revocation, report, context)
            recorded = revocation.data
            logger.info(
                "notify_key_leak_answered",
                item_id=context.item_id,
                outcome=recorded.value,
                notify_key_name=report.key_name,
                service_id=report.service_id,
            )
            if not await context.record_step(recorded.value):
                return OperationResult.transient_error("the outcome could not be recorded on the item")
        return await self._announce_once(Outcome(recorded.value), report, context)

    async def _failed(
        self, revocation: OperationResult[Revocation], report: LeakReport, context: EventContext
    ) -> OperationResult[None]:
        """Announce an unconfirmed revocation once; a transient one is retried whether or not that worked."""
        transient = revocation.status is OperationStatus.TRANSIENT_ERROR
        logger.warning(
            "notify_key_leak_not_revoked",
            item_id=context.item_id,
            status=revocation.status.value,
            error_code=revocation.error_code,
            notify_key_name=report.key_name,
            service_id=report.service_id,
        )
        announced = await self._announce_once(Outcome.RETRYING if transient else Outcome.REFUSED, report, context)
        if not transient and not announced.is_success:
            return announced
        return OperationResult.error(
            status=revocation.status,
            message=revocation.message or "the key was not revoked",
            error_code=revocation.error_code,
            retry_after=revocation.retry_after,
        )

    async def _announce_once(self, outcome: Outcome, report: LeakReport | None, context: EventContext) -> OperationResult[None]:
        step = f"announced.{outcome}"
        if step in context.steps:
            return OperationResult.success()
        if self._conversation is None:
            logger.error("notify_key_leak_not_announced", item_id=context.item_id, reason="no_conversation")
            return OperationResult.permanent_error(
                "no conversation is configured for the announcement", ErrorCode.CONFIG_NOT_CONFIGURED
            )
        result = await self._announcer.announce(self._announcement(self._conversation, outcome, report))
        if not result.is_success:
            logger.warning(
                "notify_key_leak_not_announced",
                item_id=context.item_id,
                outcome=outcome.value,
                status=result.status.value,
                error_code=result.error_code,
            )
            return result
        # Already posted, so an unrecorded step is not retried: that would post it again. The inbox marks
        # the handler done in its own write, and a lost item stops the attempt whatever is returned here.
        await context.record_step(step)
        return OperationResult.success()

    def _announcement(self, conversation: Conversation, outcome: Outcome, report: LeakReport | None) -> Announcement:
        languages = self._languages.shared_languages(
            system=conversation.system, tenant=conversation.tenant, conversation_id=conversation.conversation_id
        )

        def word(key: str, language: str, **variables: str) -> str:
            return self._translator.translate(f"{_CATALOGUE}.{key}", language, **variables)

        def body(language: str) -> str:
            result = word(f"{outcome}.result", language)
            if report is None:
                return result
            unknown = word("unknown", language)
            facts = word(
                "facts",
                language,
                key_name=self._cut(report.key_name or unknown),
                service_id=self._cut(report.service_id or unknown),
                location=self._cut(report.location or unknown),
            )
            return f"{facts}\n{result}"

        return Announcement(
            conversation=conversation,
            title=MultilingualText.of(languages, lambda language: word(f"{outcome}.title", language)),
            body=MultilingualText.of(languages, body),
        )

    def _cut(self, value: str) -> str:
        if len(value) <= self._max_value_chars:
            return value
        return value[: self._max_value_chars - 1] + _ELLIPSIS
