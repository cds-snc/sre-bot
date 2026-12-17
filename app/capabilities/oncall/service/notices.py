"""Direct messages after a swap: the people it changes are told, never the one who made it, never why.

Both surfaces (the API and Slack) call ``SwapNotices`` after a successful write. Each message is in
the recipient's own language, from the locale Slack names for them, else the instance's first
language (decisions/languages.md, direct interactions). A message that cannot be sent never fails the
swap: the caller is told who was not reached, and a WARNING names ids only.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import structlog

from capabilities.oncall.domain import Rotation, Shift
from capabilities.oncall.interfaces import ConversationPoster
from capabilities.oncall.schemas import PersonKey
from capabilities.oncall.service.messages import DOMAIN, date_token
from contracts.i18n.translator import Translator
from contracts.security import ActorReference

logger = structlog.get_logger()


@dataclass(frozen=True)
class SwapChange:
    """A swap as its people read it: the shift, who it was with before, who has it now, and whether it applies from now."""

    handle: str
    rotation: Rotation
    shift: Shift
    before: PersonKey | None
    after: PersonKey
    from_now: bool


class SwapNotices:
    """Tells the people a swap changes, in their own language."""

    def __init__(
        self,
        poster: ConversationPoster,
        translator: Translator,
        languages: Callable[[str | None], Sequence[str]],
    ) -> None:
        self._poster = poster
        self._translator = translator
        self._languages = languages

    async def swapped(self, change: SwapChange, caller: ActorReference) -> tuple[str, ...]:
        """Message everyone the swap moves except the caller; the Slack ids of those who could not be told."""
        people = [person for person in (change.before, change.after) if person is not None]
        recipients = list(dict.fromkeys(person.subject for person in people if not person.matches(caller)))
        missed: list[str] = []
        for user_id in recipients:
            told = await self._tell(user_id, change)
            if not told:
                missed.append(user_id)
        return tuple(missed)

    async def _tell(self, user_id: str, change: SwapChange) -> bool:
        locale = await self._poster.user_locale(user_id)
        language = self._languages(locale.data if locale.is_success else None)[0]
        key = "dm.swap_now" if change.from_now else "dm.swap"
        text = self._translator.translate(
            f"{DOMAIN}.{key}",
            language,
            rotation=change.rotation.name,
            person=f"<@{change.after.subject}>",
            start=date_token(change.shift.start),
            end=date_token(change.shift.end),
        )
        sent = await self._poster.direct_message(user_id, text)
        if not sent.is_success:
            logger.warning("oncall_swap_dm_failed", rotation=change.handle, user_id=user_id, error_code=sent.error_code)
        return sent.is_success
