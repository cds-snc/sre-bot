"""Unit tests for the on-call capability's ``/sre rotations`` Slack entry point.

The handlers run over ``InMemoryOnCallLookup`` (the capability's own fake at the ``OnCallLookup``
seam) seeded with rotation schedules, and a ``FakeSlackReply`` recording the modal it opens. The
wording comes from the capability's real catalogues through the host's translator, loaded as the
lifespan loads them, and the host's language policy picks the opener's language. Assertions are on
the registered commands, the ephemeral responses and the modal text Slack would render. Expected
zone abbreviations are read from ``ZoneInfo`` at run time, never pinned, so a tzdata release that
changes a province's rules changes the expectation with it.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from capabilities.oncall import plugin
from capabilities.oncall.adapters.in_memory import InMemoryOnCallLookup
from capabilities.oncall.api import (
    ROTATIONS,
    Account,
    OnCallPerson,
    Rotation,
    Schedule,
    SchedulePurpose,
    ScheduleReference,
    Shift,
)
from capabilities.oncall.domain import Coverage, shift_windows
from capabilities.oncall.entrypoints.slack import Wording, handle_rotations_help, handle_view_command, register_commands
from contracts.operations import OperationResult, OperationStatus
from contracts.slack.models import CommandPayload
from infrastructure.i18n import get_translation_service
from server.i18n.translator import CatalogueTranslator
from server.languages.policy import ConfiguredLanguagePolicy
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

HANDLE = "fielding-questions"
LOCALES = Path(plugin.__file__).parent / "locales"
TORONTO = ZoneInfo("America/Toronto")
YELLOWKNIFE = ZoneInfo("America/Yellowknife")
REGINA = ZoneInfo("America/Regina")
WEEKDAYS = Coverage(weekdays=frozenset({1, 2, 3, 4, 5}), start=time(9), end=time(17))
POLICY = ConfiguredLanguagePolicy(shared=("en-US", "fr-FR"), supported=("en-US", "fr-FR"))


@pytest.fixture(autouse=True)
def catalogues() -> Iterator[None]:
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield
    reset_translation_service()


def _wording(locale: str = "en-US") -> Wording:
    return Wording(CatalogueTranslator(get_translation_service()), POLICY.reply_languages(locale))


def _person(member_id: str) -> OnCallPerson:
    return OnCallPerson(email=None, account=Account("slack", None, member_id))


def _lookup(*shifts: Shift) -> InMemoryOnCallLookup:
    rotation = Rotation("Fielding questions", tuple(shift.person for shift in shifts), 1, shifts[0].start)
    return _seeded(rotation, shifts)


def _seeded(rotation: Rotation, shifts: tuple[Shift, ...]) -> InMemoryOnCallLookup:
    reference = ScheduleReference(ROTATIONS, HANDLE)
    schedule = Schedule(reference, "Fielding questions", (rotation,), shifts, purpose=SchedulePurpose.POINT_OF_CONTACT)
    return InMemoryOnCallLookup(schedules={reference: schedule})


def _two_shifts() -> tuple[Shift, Shift]:
    return (
        Shift(_person("U1"), datetime(2026, 9, 14, 9, tzinfo=UTC), datetime(2026, 9, 21, 9, tzinfo=UTC)),
        Shift(_person("U2"), datetime(2026, 9, 21, 9, tzinfo=UTC), datetime(2026, 9, 28, 9, tzinfo=UTC)),
    )


def _payload(locale: str = "en-US") -> CommandPayload:
    return CommandPayload(text="", user_id="U1", user_locale=locale, platform_metadata={"trigger_id": "trigger"})


def _rows(lookup: InMemoryOnCallLookup, locale: str = "en-US") -> list[str]:
    reply = FakeSlackReply()
    handle_view_command(_payload(locale), {"usergroup_handle": HANDLE}, reply, lookup, _wording(locale))
    (kwargs,) = reply.calls_to("open_view")
    return [block["text"]["text"] for block in kwargs["view"]["blocks"]]


def _covered(*zones: tuple[OnCallPerson, ZoneInfo], members: tuple[OnCallPerson, ...], start: datetime) -> InMemoryOnCallLookup:
    rotation = Rotation("Fielding questions", members, 1, start, coverage=WEEKDAYS, member_zones=zones)
    return _seeded(rotation, shift_windows(rotation, start, len(members))[: len(members)])


def _abbreviation(year: int, month: int, day: int, zone: ZoneInfo) -> str:
    return datetime(year, month, day, 9, tzinfo=zone).tzname() or ""


def _keys(language: str) -> set[str]:
    return set(yaml.safe_load((LOCALES / f"oncall.{language}.yml").read_text(encoding="utf-8"))["oncall"])


def test_both_catalogues_have_the_same_keys() -> None:
    assert _keys("en-US") == _keys("fr-FR")


def test_register_commands_adds_rotations_help_view_swap_and_timeoff_under_sre_with_catalogue_descriptions() -> None:
    registrar = FakeSlackRegistrar()

    register_commands(registrar)

    assert [(entry["command"], entry["parent"]) for entry in registrar.commands] == [
        ("rotations", "sre"),
        ("view", "sre.rotations"),
        ("swap", "sre.rotations"),
        ("timeoff", "sre.rotations"),
        ("add", "sre.rotations.timeoff"),
        ("list", "sre.rotations.timeoff"),
        ("remove", "sre.rotations.timeoff"),
    ]
    parent, view, *_ = registrar.commands
    keys = _keys("en-US")
    for entry in registrar.commands:
        assert entry["description_key"].removeprefix("oncall.") in keys
        for argument in entry.get("arguments") or ():
            assert argument.description_key.removeprefix("oncall.") in keys
    assert parent["description_key"] == "oncall.command.rotations.description"
    assert view["description_key"] == "oncall.command.view.description"
    assert view["usage_hint"] == "<usergroup-handle>"
    assert view["arguments"][0].description_key == "oncall.argument.usergroup_handle"


def test_rotations_help_lists_the_view_command_and_the_capability_readme() -> None:
    response = handle_rotations_help(CommandPayload(text="", user_id="U1"), _wording())

    assert response.ephemeral is True
    assert "Manage user rotations" in response.message
    assert "`/sre rotations view <usergroup-handle>`" in response.message
    assert "app/capabilities/oncall/README.md" in response.message


def test_rotations_help_lists_swap_and_time_off() -> None:
    response = handle_rotations_help(CommandPayload(text="", user_id="U1"), _wording())

    assert "`/sre rotations swap <usergroup-handle> <YYYY-MM-DD> <@person>`" in response.message
    assert "`/sre rotations timeoff add|list|remove`" in response.message


def test_a_swapped_shift_and_a_flagged_one_are_marked_without_a_reason() -> None:
    """The view marks a swap and a swap naming someone off the roster; who was replaced and why are never shown."""
    original, other = _two_shifts()
    swapped = Shift(_person("U2"), original.start, original.end, swapped_from=_person("U1"))
    flagged = Shift(other.person, other.start, other.end, needs_attention=True)
    rotation = Rotation("Fielding questions", (_person("U1"), _person("U2")), 1, original.start)

    english = _rows(_seeded(rotation, (swapped, flagged)))
    french = _rows(_seeded(rotation, (swapped, flagged)), "fr-FR")

    assert english[0].startswith("<@U2> |") and english[0].endswith("_(swapped)_")
    assert "<@U1>" not in english[0]
    assert english[1].endswith("_(needs attention)_")
    assert french[0].endswith("_(échange)_") and french[1].endswith("_(à vérifier)_")


def test_rotations_help_is_in_french_for_a_french_opener() -> None:
    response = handle_rotations_help(CommandPayload(text="", user_id="U1", user_locale="fr-FR"), _wording("fr-FR"))

    assert "Gérer les rotations d'utilisateurs" in response.message
    assert "Manage user rotations" not in response.message


def test_view_command_opens_modal_with_one_section_per_shift() -> None:
    reply = FakeSlackReply()

    response = handle_view_command(_payload(), {"usergroup_handle": HANDLE}, reply, _lookup(*_two_shifts()), _wording())

    assert response.message == ""
    assert response.ephemeral is True
    (kwargs,) = reply.calls_to("open_view")
    assert kwargs["trigger_id"] == "trigger"
    assert kwargs["view"]["title"]["text"] == "User rotation"
    assert [block["text"]["text"] for block in kwargs["view"]["blocks"]] == [
        "<@U1> | <!date^1789376400^{date_short} {time}|2026-09-14 09:00 UTC> - <!date^1789981200^{date_short} {time}|2026-09-21 09:00 UTC>",
        "<@U2> | <!date^1789981200^{date_short} {time}|2026-09-21 09:00 UTC> - <!date^1790586000^{date_short} {time}|2026-09-28 09:00 UTC>",
    ]


def test_a_members_hours_are_written_in_their_own_zone_in_winter_and_summer() -> None:
    # The western member's 09:00-17:00 is their own fact: the same text for every reader, with the
    # abbreviation tzdata gives their zone on the shift's first covered day.
    west, east = _person("U0WEST"), _person("U0EAST")
    zones = ((west, YELLOWKNIFE),)

    winter = _rows(_covered(*zones, members=(west, east), start=datetime(2027, 1, 4, 9, tzinfo=TORONTO)))
    summer = _rows(_covered(*zones, members=(west, east), start=datetime(2027, 6, 7, 9, tzinfo=TORONTO)))

    assert winter[0].splitlines()[1] == f"Mon–Fri 09:00–17:00 {_abbreviation(2027, 1, 4, YELLOWKNIFE)}"
    assert summer[0].splitlines()[1] == f"Mon–Fri 09:00–17:00 {_abbreviation(2027, 6, 7, YELLOWKNIFE)}"
    assert winter[1].splitlines()[1] == f"Mon–Fri 09:00–17:00 {_abbreviation(2027, 1, 11, TORONTO)}"
    assert summer[1].splitlines()[1] == f"Mon–Fri 09:00–17:00 {_abbreviation(2027, 6, 14, TORONTO)}"


def test_hours_stay_the_members_own_across_the_rotations_daylight_saving_change() -> None:
    # Toronto moves its clocks on 2027-03-14 and Regina does not: the Regina member's row reads the
    # same 09:00-17:00 on both sides of the change.
    member = _person("U0PRAIRIE")
    rows = _rows(_covered((member, REGINA), members=(member, member), start=datetime(2027, 3, 8, 9, tzinfo=TORONTO)))

    assert [row.splitlines()[1] for row in rows] == [
        f"Mon–Fri 09:00–17:00 {_abbreviation(2027, 3, 8, REGINA)}",
        f"Mon–Fri 09:00–17:00 {_abbreviation(2027, 3, 15, REGINA)}",
    ]


def test_a_french_opener_reads_french_weekdays_and_title() -> None:
    member = _person("U0EAST")
    reply = FakeSlackReply()
    lookup = _covered(members=(member,), start=datetime(2027, 1, 4, 9, tzinfo=TORONTO))

    handle_view_command(_payload("fr-FR"), {"usergroup_handle": HANDLE}, reply, lookup, _wording("fr-FR"))

    (kwargs,) = reply.calls_to("open_view")
    assert kwargs["view"]["title"]["text"] == "Rotation d'utilisateurs"
    assert kwargs["view"]["close"]["text"] == "Fermer"
    assert kwargs["view"]["blocks"][0]["text"]["text"].splitlines()[1] == (
        f"lun.–ven. 09:00–17:00 {_abbreviation(2027, 1, 4, TORONTO)}"
    )


@pytest.mark.parametrize(
    ("weekdays", "text"),
    [({1, 3, 5}, "Mon, Wed, Fri"), ({1, 2}, "Mon, Tue"), ({1, 2, 3, 6, 7}, "Mon–Wed, Sat, Sun"), ({4}, "Thu")],
)
def test_weekdays_are_named_with_runs_of_three_or_more_as_a_range(weekdays: set[int], text: str) -> None:
    member = _person("U0EAST")
    start = datetime(2027, 1, 4, 9, tzinfo=TORONTO)
    coverage = Coverage(weekdays=frozenset(weekdays), start=time(9), end=time(17))
    rotation = Rotation("Fielding questions", (member,), 1, start, coverage=coverage)

    (row,) = _rows(_seeded(rotation, shift_windows(rotation, start, 0)))

    assert row.splitlines()[1].startswith(f"{text} 09:00–17:00 ")


def test_a_rotation_without_coverage_shows_the_shift_only() -> None:
    rows = _rows(_lookup(*_two_shifts()))

    assert all(len(row.splitlines()) == 1 for row in rows)


def test_view_command_for_an_unknown_handle_reports_no_rotation() -> None:
    reply = FakeSlackReply()

    response = handle_view_command(_payload(), {"usergroup_handle": "nobody"}, reply, _lookup(*_two_shifts()), _wording())

    assert response.message == "No user rotation configured for `nobody`."
    assert reply.calls == []


def test_view_command_reports_failure_when_the_modal_cannot_be_opened() -> None:
    reply = FakeSlackReply(OperationResult.error(OperationStatus.PERMANENT_ERROR, "expired", error_code="expired_trigger_id"))

    response = handle_view_command(_payload(), {"usergroup_handle": HANDLE}, reply, _lookup(*_two_shifts()), _wording())

    assert response.message == "Unable to open the user rotation view."
    assert response.ephemeral is True


def test_view_command_without_trigger_id_opens_nothing() -> None:
    reply = FakeSlackReply()
    payload = CommandPayload(text="", user_id="U1")

    response = handle_view_command(payload, {"usergroup_handle": HANDLE}, reply, _lookup(*_two_shifts()), _wording())

    assert response.message == "Unable to open the user rotation view."
    assert reply.calls == []
