"""Behavior tests for a link notice's text: the reader's language, what changed, when, who, why and where to report.

The sender runs over the shared world (tests/unit/capabilities/people/link_notice_fakes.py) with the
people catalogues loaded through the host translator and the instance languages English then French.
A reader's Slack locale is scripted on the Slack fake; assertions read the message it accepted.
"""

from collections.abc import Iterator

import pytest

from capabilities.people import plugin
from capabilities.people.api import Provenance
from capabilities.people.domain import LinkNoticeDraft, NoticeBy, SlackReader
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.unit.capabilities.people.link_notice_fakes import CALLER, CONTACT, World

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def catalogues() -> Iterator[None]:
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield
    reset_translation_service()


async def _told(world: World, locale: str | None) -> str:
    world.slack.readers["U0ALICE"] = SlackReader(user_id="U0ALICE", locale=locale)
    await world.run()
    ((_, text),) = world.slack.sent
    return text


async def test_an_imported_link_says_what_changed_when_by_whom_and_where_to_report_in_english() -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")

    text = await _told(world, "en-US")

    assert "Your Slack account was linked" in text and "*Alice Martin*" in text
    assert f"<!date^{int(world.clock.now.timestamp())}^" in text
    assert "the directory import" in text
    assert f"<#{CONTACT}>" in text
    assert "@" not in text.replace("<@", "")


@pytest.mark.parametrize("locale", ["fr-CA", "fr-FR"])
async def test_a_french_reader_reads_it_in_french(locale: str) -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")

    text = await _told(world, locale)

    assert "Votre compte Slack a été lié" in text and f"<#{CONTACT}>" in text


@pytest.mark.parametrize("locale", ["de-DE", None])
async def test_a_reader_whose_language_has_no_catalogue_reads_the_instances_first_language(locale: str | None) -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")

    text = await _told(world, locale)

    assert text.startswith("Your Slack account was linked")


async def test_an_sre_unlink_names_the_admin_and_the_reason() -> None:
    world = World()
    person_id = await world.person()
    account = await world.link(person_id, "U0ALICE", draft=None)
    draft = LinkNoticeDraft(NoticeBy.SRE, admin_id="U0ADMIN", reason="guest account moved")
    await world.people.unlink(CALLER, person_id, account, Provenance.ADMIN, notice=draft)

    text = await _told(world, "en-US")

    assert "Your Slack account was unlinked" in text
    assert "<@U0ADMIN>" in text and "Reason: guest account moved" in text


async def test_another_account_of_the_person_is_told_which_account_changed() -> None:
    world = World()
    person_id = await world.person()
    await world.link(person_id, "U0OTHER", draft=None)
    await world.link(person_id, "U0ALICE")

    await world.run()

    other = dict(world.slack.sent)["U0OTHER"]
    assert "<@U0ALICE>" in other and "Your record" in other


async def test_a_person_without_a_display_name_is_named_generically() -> None:
    world = World()
    await world.link(await world.person(name=None), "U0ALICE")

    text = await _told(world, "en-US")

    assert "*a person with no name on record*" in text


async def test_slack_markup_in_a_name_or_reason_is_shown_as_text_not_acted_on() -> None:
    world = World()
    person_id = await world.person(name="Eve <!channel> & <@U0BOSS>")
    account = await world.link(person_id, "U0ALICE", draft=None)
    draft = LinkNoticeDraft(NoticeBy.SRE, admin_id="U0ADMIN", reason="see <https://evil.example|here>")
    await world.people.unlink(CALLER, person_id, account, Provenance.ADMIN, notice=draft)

    text = await _told(world, "en-US")

    assert "<!channel>" not in text and "<@U0BOSS>" not in text and "<https://evil.example" not in text
    assert "Eve &lt;!channel&gt; &amp; &lt;@U0BOSS&gt;" in text
    assert "&lt;https://evil.example|here&gt;" in text
    assert "<@U0ADMIN>" in text
