"""Unit tests for ``/sre rotations swap`` and ``/sre rotations timeoff``.

The handlers run over a RotationDesk on the real RotationAdmin and in-memory managed content
(managed_fixtures: Alice, Bob and Carol, one week each from Monday 2027-01-04 09:00 Toronto) with a
settable clock, and SwapNotices over a fake poster that records direct messages and names each
user's locale. The wording comes from the capability's real catalogues through the host translator.
Assertions are on the ephemeral reply the caller reads, the swap or time off stored, and the direct
messages sent.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest

from capabilities.oncall import plugin
from capabilities.oncall.entrypoints.slack import (
    Wording,
    handle_swap_command,
    handle_timeoff_add,
    handle_timeoff_list,
    handle_timeoff_remove,
)
from capabilities.oncall.service.desk import RotationDesk
from capabilities.oncall.service.notices import SwapNotices
from contracts.operations import OperationResult
from contracts.slack.models import CommandPayload
from infrastructure.i18n import get_translation_service
from server.i18n.translator import CatalogueTranslator
from server.languages.policy import ConfiguredLanguagePolicy
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.unit.capabilities.oncall.managed_fixtures import HANDLE, TEAM, WORKSPACE, Clock, build_admin, local

pytestmark = pytest.mark.unit

POLICY = ConfiguredLanguagePolicy(shared=("en-US", "fr-FR"), supported=("en-US", "fr-FR"))
BOBS_WEEK = date(2027, 1, 11)


@pytest.fixture(autouse=True)
def catalogues() -> Iterator[None]:
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield
    reset_translation_service()


@dataclass
class Poster:
    """Records direct messages; ``locales`` names each user's Slack locale, ``refuse`` users who cannot be messaged."""

    locales: Mapping[str, str] = field(default_factory=dict)
    refuse: frozenset[str] = frozenset()
    sent: list[tuple[str, str]] = field(default_factory=list)

    async def post(self, channel_id: str, text: str) -> OperationResult[None]:
        raise AssertionError("a swap posts in no channel")

    async def direct_message(self, user_id: str, text: str) -> OperationResult[None]:
        if user_id in self.refuse:
            return OperationResult.permanent_error("cannot_dm_bot")
        self.sent.append((user_id, text))
        return OperationResult.success()

    async def user_locale(self, user_id: str) -> OperationResult[str]:
        return OperationResult.success(self.locales.get(user_id, "en-US"))


@dataclass
class Desk:
    desk: RotationDesk
    clock: Clock
    poster: Poster


def _translator() -> CatalogueTranslator:
    return CatalogueTranslator(get_translation_service())


def _desk(today: date, poster: Poster | None = None) -> Desk:
    clock = Clock(local(today, 12))
    sender = poster or Poster()
    notices = SwapNotices(sender, _translator(), POLICY.reply_languages)
    return Desk(RotationDesk(build_admin(clock), notices=notices, workspace=WORKSPACE, clock=clock), clock, sender)


def _wording(locale: str = "en-US") -> Wording:
    return Wording(_translator(), POLICY.reply_languages(locale))


def _payload(user_id: str, locale: str = "en-US", team: str | None = TEAM) -> CommandPayload:
    return CommandPayload(text="", user_id=user_id, user_locale=locale, platform_metadata={"team_id": team} if team else {})


def _swap(d: Desk, user_id: str, day: str, person: str, locale: str = "en-US", handle: str = HANDLE) -> str:
    args: dict[str, Any] = {"usergroup_handle": handle, "day": day, "person": person}
    response = handle_swap_command(_payload(user_id, locale), args, d.desk, _wording(locale), now=d.clock.now)
    assert response.ephemeral is True
    return response.message


def _stored(d: Desk, shift: date) -> list[str]:
    import asyncio  # noqa: PLC0415 - the handlers' own bridge, used here to read back what they wrote

    live = asyncio.run(d.desk.admin.swap_of(HANDLE, shift)).data
    return [] if live is None or live.item is None else [handover.to.subject for handover in live.item.handovers]


def test_the_member_swaps_a_future_week_named_by_any_of_its_days_and_the_substitute_is_told_in_their_language() -> None:
    """Bob names the Wednesday of his week: Carol has the whole week, and her direct message is in French."""
    d = _desk(date(2027, 1, 6), Poster(locales={"UCAROL": "fr-CA"}))

    reply = _swap(d, "UBOB", "2027-01-13", "<@UCAROL|carol>")

    assert reply.startswith("<@UCAROL> now covers the shift from <!date^")
    assert _stored(d, BOBS_WEEK) == ["UCAROL"]
    ((user, text),) = d.poster.sent
    assert user == "UCAROL" and text.startswith("CanadaLogin website ATC : <@UCAROL> couvre le quart du")


def test_on_the_shift_in_progress_the_substitute_takes_the_rest_and_the_scheduled_member_is_told() -> None:
    """Carol takes over Bob's week on Wednesday: from now on, and Bob gets a direct message."""
    d = _desk(date(2027, 1, 13))

    reply = _swap(d, "UCAROL", "2027-01-11", "UCAROL")

    assert reply.startswith("<@UCAROL> now covers the rest of the shift, from now until <!date^")
    assert _stored(d, BOBS_WEEK) == ["UCAROL"]
    assert [user for user, _ in d.poster.sent] == ["UBOB"]


def test_naming_the_scheduled_member_undoes_a_future_swap_and_tells_the_substitute() -> None:
    d = _desk(date(2027, 1, 6))
    _swap(d, "UBOB", "2027-01-11", "UCAROL")
    d.poster.sent.clear()

    reply = _swap(d, "UBOB", "2027-01-11", "<@UBOB>")

    assert reply.startswith("The swap is removed: <@UBOB> covers the shift from")
    assert _stored(d, BOBS_WEEK) == []
    assert [user for user, _ in d.poster.sent] == ["UCAROL"]


def test_naming_the_scheduled_member_without_a_swap_changes_nothing() -> None:
    d = _desk(date(2027, 1, 6))

    reply = _swap(d, "UBOB", "2027-01-11", "UBOB")

    assert reply == "<@UBOB> already covers that shift; nothing changed."
    assert d.poster.sent == []


def test_on_the_shift_in_progress_naming_the_scheduled_member_swaps_it_back() -> None:
    """Bob hands Tuesday on to Carol, then takes the shift back on Wednesday: both handovers are kept."""
    d = _desk(date(2027, 1, 12))
    _swap(d, "UBOB", "2027-01-11", "UCAROL")
    d.clock.now = local(date(2027, 1, 13), 12)

    reply = _swap(d, "UBOB", "2027-01-11", "UBOB")

    assert reply.startswith("<@UBOB> now covers the rest of the shift")
    assert _stored(d, BOBS_WEEK) == ["UCAROL", "UBOB"]


def test_another_member_may_not_swap_someone_elses_week() -> None:
    d = _desk(date(2027, 1, 6))

    reply = _swap(d, "UALICE", "2027-01-11", "UCAROL")

    assert reply == "Only the shift's member, the person taking it, or a rotation manager can change it."
    assert _stored(d, BOBS_WEEK) == []


@pytest.mark.parametrize(
    ("caller", "day", "person", "locale", "expected"),
    [
        ("UBOB", "2027-01-11", "UNOBODY", "en-US", "That person is not on this rotation."),
        ("UBOB", "2027-01-11", "UNOBODY", "fr-FR", "Cette personne ne fait pas partie de cette rotation."),
        ("UCAROL", "2026-12-28", "UALICE", "en-US", "That shift is over; a past shift never changes."),
        ("UBOB", "next week", "UCAROL", "en-US", "Write dates as YYYY-MM-DD."),
        ("UBOB", "2027-01-11", "@carol", "en-US", "Name the person with an @mention."),
    ],
    ids=["off-roster", "off-roster-fr", "past", "bad-date", "unescaped-name"],
)
def test_a_refused_swap_says_why_in_the_readers_language(caller: str, day: str, person: str, locale: str, expected: str) -> None:
    d = _desk(date(2027, 1, 6))

    assert _swap(d, caller, day, person, locale) == expected


def test_an_unknown_rotation_is_named() -> None:
    d = _desk(date(2027, 1, 6))

    assert _swap(d, "UBOB", "2027-01-11", "UCAROL", handle="nope") == "No user rotation configured for `nope`."


def test_a_direct_message_that_cannot_be_sent_is_named_in_the_reply_and_the_swap_stands() -> None:
    d = _desk(date(2027, 1, 6), Poster(refuse=frozenset({"UCAROL"})))

    reply = _swap(d, "UBOB", "2027-01-11", "UCAROL")

    assert reply.endswith("I could not send a direct message to <@UCAROL>; let them know.")
    assert _stored(d, BOBS_WEEK) == ["UCAROL"]


def test_a_command_without_its_workspace_changes_nothing() -> None:
    d = _desk(date(2027, 1, 6))
    args = {"usergroup_handle": HANDLE, "day": "2027-01-11", "person": "UCAROL"}

    response = handle_swap_command(_payload("UBOB", team=None), args, d.desk, _wording(), now=d.clock.now)

    assert response.message == "Unable to open the user rotation view."
    assert _stored(d, BOBS_WEEK) == []


def _timeoff(handler: Any, d: Desk, user_id: str, *days: str, locale: str = "en-US") -> str:
    payload = _payload(user_id, locale)
    if days:
        return handler(payload, {"first_day": days[0], "last_day": days[1]}, d.desk, _wording(locale)).message
    return handler(payload, d.desk, _wording(locale)).message


def test_a_member_declares_lists_and_removes_their_time_off_by_its_dates() -> None:
    d = _desk(date(2027, 1, 6))

    added = _timeoff(handle_timeoff_add, d, "UBOB", "2027-01-12", "2027-01-13")
    listed = _timeoff(handle_timeoff_list, d, "UBOB")
    others = _timeoff(handle_timeoff_list, d, "UALICE")
    removed = _timeoff(handle_timeoff_remove, d, "UBOB", "2027-01-12", "2027-01-13")
    after = _timeoff(handle_timeoff_list, d, "UBOB")

    assert added == "Your time off from 2027-01-12 to 2027-01-13 is recorded."
    assert listed == "Your declared time off:\n• 2027-01-12 – 2027-01-13"
    assert "a1" not in listed
    assert others == "You have no declared time off."
    assert removed == "Your time off from 2027-01-12 to 2027-01-13 is removed."
    assert after == "You have no declared time off."


@pytest.mark.parametrize(
    ("user_id", "days", "expected"),
    [
        ("UBOB", ("2027-01-13", "2027-01-12"), "The first day comes on or before the last day."),
        ("UNOBODY", ("2027-01-12", "2027-01-13"), "You are not on any rotation."),
        ("UBOB", ("2027-01-01", "2027-01-02"), "That time off has already ended."),
        ("UBOB", ("12/01/2027", "2027-01-13"), "Write dates as YYYY-MM-DD."),
    ],
    ids=["reversed", "on-no-rotation", "over", "bad-date"],
)
def test_a_refused_time_off_says_why(user_id: str, days: tuple[str, str], expected: str) -> None:
    d = _desk(date(2027, 1, 6))

    assert _timeoff(handle_timeoff_add, d, user_id, *days) == expected


def test_removing_time_off_that_does_not_exist_names_the_dates() -> None:
    d = _desk(date(2027, 1, 6))
    _timeoff(handle_timeoff_add, d, "UBOB", "2027-01-12", "2027-01-13")

    reply = _timeoff(handle_timeoff_remove, d, "UBOB", "2027-01-12", "2027-01-14")

    assert reply == "You have no time off from 2027-01-12 to 2027-01-14."


def test_time_off_replies_are_in_french_for_a_french_caller() -> None:
    d = _desk(date(2027, 1, 6))

    assert _timeoff(handle_timeoff_list, d, "UBOB", locale="fr-FR") == "Vous n'avez aucune absence déclarée."
