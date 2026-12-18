"""Pinning tests for ``/sre webhooks`` and the interactions of the modals it opens.

Each test enters through ``/sre webhooks`` and ``slack_bolt.App.dispatch``; every modal id is
read from the view the bot opened. The webhook store (a DynamoDB client), the Slack Web API and
``response_url`` are faked at their external edges, and the stored webhooks are read back through
domain values. Views are asserted by what a user reads in them, not by their layout.
``test_legacy_only_webhook_admin_*`` tests pin behaviour decisions/webhooks.md ends.
"""

import json
from typing import Any

import pytest
from slack_bolt import BoltResponse
from slack_sdk.errors import SlackApiError

from .conftest import (
    CHANNEL_ID,
    CLICK_TRIGGER_ID,
    TRIGGER_ID,
    USER_ID,
    VIEW_ID,
    WEBHOOK_ID,
    WebhookAdminSurface,
    click_payload,
    last_view,
    select_payload,
    submission_payload,
    view_elements,
    view_text,
)

pytestmark = pytest.mark.integration

OTHER_CHANNEL = "C0OTHER"
FIELD_KINDS = {"name": "plain_text_input", "channel": "channels_select", "hook_type": "static_select"}
UNAVAILABLE = ("Webhooks are temporarily unavailable", "Les webhooks sont temporairement indisponibles")


def element(view: dict[str, Any], kind: str) -> dict[str, Any]:
    """The one interactive element of type ``kind`` in ``view``."""
    (found,) = [item for item in view_elements(view) if item["type"] == kind]
    return found


def webhook_button(view: dict[str, Any], webhook_id: str, *, reveal: bool) -> dict[str, Any]:
    """The reveal button of a listed webhook, or the other button it carries, which enables or disables it."""
    buttons = [item for item in view_elements(view) if item.get("value") == webhook_id]
    (found,) = [item for item in buttons if (item["text"]["text"] == "Reveal") is reveal]
    return found


def paging_button(surface: WebhookAdminSurface, view: dict[str, Any]) -> dict[str, Any]:
    """The one button of a list that belongs to no webhook."""
    (found,) = [item for item in view_elements(view) if item["value"] not in surface.records.ids()]
    return found


def click(surface: WebhookAdminSurface, view: dict[str, Any], button: dict[str, Any]) -> BoltResponse:
    """Press ``button`` of the open ``view``; the press is acked with an empty body."""
    response = surface.slack.interaction(click_payload(view, button))
    assert (response.status, response.body) == (200, "")
    return response


def submit_create_form(surface: WebhookAdminSurface, **answers: str) -> BoltResponse:
    """Open the create form and submit it with ``answers`` by field; the rest keeps what the form preselects."""
    view = surface.open("webhooks create")
    by_block = {input_block(view, FIELD_KINDS[field]): answer for field, answer in answers.items()}
    return surface.slack.interaction(submission_payload(view, by_block))


def input_block(view: dict[str, Any], kind: str) -> str:
    """The id of the block that holds the form's field of type ``kind``."""
    (found,) = [
        block["block_id"]
        for block in view["blocks"]
        if any(item["type"] == kind for item in [*block.get("elements", []), block.get("element", {"type": ""})])
    ]
    return str(found)


def only_reply(surface: WebhookAdminSurface) -> str:
    """The text of the single ephemeral reply to the command."""
    (reply,) = surface.slack.responses
    assert reply["response_type"] == "ephemeral"
    return str(reply["text"])


def seed_active(surface: WebhookAdminSurface, count: int, channel: str = CHANNEL_ID) -> list[str]:
    """Store ``count`` enabled webhooks named ``hook 0`` onward on ``channel`` and return their names."""
    names = [f"hook {index}" for index in range(count)]
    for index, name in enumerate(names):
        surface.records.seed(f"{channel}-{index}", channel=channel, name=name)
    return names


def listed(view: dict[str, Any], names: list[str]) -> list[str]:
    """Which of ``names`` a user reads in ``view``."""
    lines = view_text(view).split("\n")
    return [name for name in names if name in lines]


def assert_unavailable(view: dict[str, Any]) -> None:
    """The view says, in both languages, that webhooks are unavailable."""
    assert all(text in view_text(view) for text in UNAVAILABLE)


# --- create -----------------------------------------------------------------


def test_webhook_admin_create_opens_the_form_on_the_current_channel(webhook_admin_surface: WebhookAdminSurface) -> None:
    """The command opens a form on its own trigger, with the channel it was sent from preselected."""
    response = webhook_admin_surface.sre("webhooks create")

    (opened,) = webhook_admin_surface.slack.client.calls_to("views_open")
    assert response.status == 200
    assert opened["trigger_id"] == TRIGGER_ID
    assert element(opened["view"], "channels_select")["initial_channel"] == CHANNEL_ID
    assert element(opened["view"], "plain_text_input")


def test_webhook_admin_create_submission_stores_the_webhook_and_tells_the_channel(
    webhook_admin_surface: WebhookAdminSurface,
) -> None:
    """The bot joins the chosen channel, announces the webhook there and gives its URL to the creator alone."""
    response = submit_create_form(webhook_admin_surface, name="notify prod alerts", channel=OTHER_CHANNEL)

    client = webhook_admin_surface.slack.client
    (webhook_id,) = webhook_admin_surface.records.ids()
    assert (response.status, response.body) == (200, "")
    assert webhook_admin_surface.records.is_active(webhook_id)
    assert [call["channel"] for call in client.calls_to("conversations_join")] == [OTHER_CHANNEL]
    (announced,) = webhook_admin_surface.posts()
    assert announced["channel"] == OTHER_CHANNEL
    assert f"<@{USER_ID}>" in announced["text"]
    assert "notify prod alerts" in announced["text"]
    assert webhook_id not in announced["text"]
    (private,) = client.calls_to("chat_postEphemeral")
    assert (private["channel"], private["user"]) == (OTHER_CHANNEL, USER_ID)
    assert private["text"].endswith(f"/hook/{webhook_id}")
    assert listed(webhook_admin_surface.open("webhooks list"), ["notify prod alerts"]) == ["notify prod alerts"]


def _channel(**flags: bool) -> dict[str, Any]:
    """A ``conversations.info`` answer for the chosen channel with the given flags."""
    return {"ok": True, "channel": {"id": OTHER_CHANNEL, **flags}}


@pytest.mark.parametrize(
    "answer",
    [
        _channel(is_private=True, is_member=False),
        _channel(is_im=True),
        _channel(is_mpim=True, is_private=True),
        _channel(is_archived=True, is_member=True),
        SlackApiError("refused", {"ok": False, "error": "channel_not_found"}),
    ],
    ids=["private-not-member", "dm", "group-dm", "archived", "unreadable"],
)
def test_webhook_admin_create_refuses_a_channel_the_bot_cannot_post_in_before_storing_anything(
    webhook_admin_surface: WebhookAdminSurface, answer: dict[str, Any] | SlackApiError
) -> None:
    """A channel the bot cannot post in stores no webhook, joins nothing and tells the creator by direct message.

    The direct message is asserted by the channel it names and by its pointer to add the bot.
    """
    client = webhook_admin_surface.slack.client
    client.replies["conversations_info"] = answer

    response = submit_create_form(webhook_admin_surface, name="notify prod alerts", channel=OTHER_CHANNEL)

    assert (response.status, response.body) == (200, "")
    assert webhook_admin_surface.records.ids() == []
    assert client.calls_to("conversations_join") == []
    assert client.calls_to("chat_postEphemeral") == []
    (told,) = webhook_admin_surface.posts()
    assert told["channel"] == USER_ID
    assert f"<#{OTHER_CHANNEL}>" in told["text"] and "add the SRE bot" in told["text"]


def test_webhook_admin_create_refuses_a_public_channel_whose_join_slack_refuses(
    webhook_admin_surface: WebhookAdminSurface,
) -> None:
    """A join Slack refuses (here for the channel's type) stores no webhook and tells the creator."""
    client = webhook_admin_surface.slack.client
    client.replies["conversations_info"] = _channel(is_private=False, is_member=False)
    client.replies["conversations_join"] = SlackApiError(
        "refused", {"ok": False, "error": "method_not_supported_for_channel_type"}
    )

    submit_create_form(webhook_admin_surface, name="notify prod alerts", channel=OTHER_CHANNEL)

    assert webhook_admin_surface.records.ids() == []
    (told,) = webhook_admin_surface.posts()
    assert told["channel"] == USER_ID


def test_webhook_admin_create_in_a_private_channel_the_bot_is_in_does_not_join_and_answers_as_usual(
    webhook_admin_surface: WebhookAdminSurface,
) -> None:
    """A private channel that already has the bot gets the webhook, the announcement and the creator's URL, with no join."""
    client = webhook_admin_surface.slack.client
    client.replies["conversations_info"] = _channel(is_private=True, is_member=True)

    submit_create_form(webhook_admin_surface, name="notify prod alerts", channel=OTHER_CHANNEL)

    (webhook_id,) = webhook_admin_surface.records.ids()
    assert client.calls_to("conversations_join") == []
    (announced,) = webhook_admin_surface.posts()
    assert announced["channel"] == OTHER_CHANNEL
    (private,) = client.calls_to("chat_postEphemeral")
    assert private["text"].endswith(f"/hook/{webhook_id}")


def test_webhook_admin_create_keeps_the_preselected_channel(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A form submitted without picking a channel creates the webhook on the channel the command was sent from."""
    submit_create_form(webhook_admin_surface, name="a" * 80)

    (announced,) = webhook_admin_surface.posts()
    assert announced["channel"] == CHANNEL_ID
    assert len(webhook_admin_surface.records.ids()) == 1


@pytest.mark.parametrize("name", ["a" * 81, "prod/alerts", "<!channel>"])
def test_webhook_admin_create_rejects_an_invalid_name(webhook_admin_surface: WebhookAdminSurface, name: str) -> None:
    """A name over 80 characters or with a disallowed character gets a field error; nothing is stored or posted.

    The error is asserted on the name field, not by its wording.
    """
    response = submit_create_form(webhook_admin_surface, name=name)

    answer = json.loads(response.body)
    view = last_view(webhook_admin_surface.slack.client)
    assert answer["response_action"] == "errors"
    assert list(answer["errors"]) == [input_block(view, "plain_text_input")]
    assert webhook_admin_surface.records.ids() == []
    assert webhook_admin_surface.posts() == []
    assert webhook_admin_surface.slack.client.calls_to("conversations_join") == []


def test_webhook_admin_create_store_failure_tells_the_channel_and_the_creator(
    webhook_admin_surface: WebhookAdminSurface,
) -> None:
    """When the write fails the channel and the creator are told, and nobody is given a URL."""
    webhook_admin_surface.records.fail_writes("InternalServerError")

    response = submit_create_form(webhook_admin_surface, name="notify prod alerts")

    (announced,) = webhook_admin_surface.posts()
    (private,) = webhook_admin_surface.slack.client.calls_to("chat_postEphemeral")
    assert response.status == 200
    assert webhook_admin_surface.records.ids() == []
    assert "went wrong" in announced["text"]
    assert "notify prod alerts" in announced["text"]
    assert "went wrong" in private["text"]
    assert "/hook/" not in announced["text"] + private["text"]


def assert_select_is_only_acked(surface: WebhookAdminSurface, kind: str, answer: str) -> None:
    """Picking ``answer`` in the form is acked; no Slack call is made and the store is neither read nor written."""
    view = surface.open("webhooks create")
    calls = len(surface.slack.client.calls)

    response = surface.slack.interaction(select_payload(view, element(view, kind), answer))

    assert (response.status, response.body) == (200, "")
    assert len(surface.slack.client.calls) == calls
    assert surface.records.reads == 0
    assert surface.records.ids() == []


def test_webhook_admin_form_channel_select_is_only_acked(webhook_admin_surface: WebhookAdminSurface) -> None:
    """Picking a channel in the form does nothing until the form is submitted."""
    assert_select_is_only_acked(webhook_admin_surface, "channels_select", OTHER_CHANNEL)


# --- list and text replies --------------------------------------------------


def test_webhook_admin_bare_command_lists_this_channels_webhooks(webhook_admin_surface: WebhookAdminSurface) -> None:
    """``/sre webhooks`` lists the webhooks of the channel it was sent from, enabled and disabled."""
    webhook_admin_surface.records.seed("here", channel=CHANNEL_ID, name="here")
    webhook_admin_surface.records.seed("off", channel=CHANNEL_ID, name="off", active=False)
    webhook_admin_surface.records.seed("there", channel=OTHER_CHANNEL, name="there")

    view = webhook_admin_surface.open("webhooks")

    assert listed(view, ["here", "off", "there"]) == ["here", "off"]


def test_webhook_admin_list_shows_every_channels_webhooks(webhook_admin_surface: WebhookAdminSurface) -> None:
    """``/sre webhooks list`` lists every webhook with its channel."""
    webhook_admin_surface.records.seed("here", channel=CHANNEL_ID, name="here")
    webhook_admin_surface.records.seed("there", channel=OTHER_CHANNEL, name="there", active=False)

    view = webhook_admin_surface.open("webhooks list")

    assert listed(view, ["here", "there"]) == ["here", "there"]
    assert f"<#{CHANNEL_ID}>" in view_text(view)
    assert f"<#{OTHER_CHANNEL}>" in view_text(view)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("webhooks", "No webhooks found"),
        ("webhooks list", "No webhooks found"),
        ("webhooks help", "/sre webhooks create"),
        ("webhooks frobnicate", "frobnicate"),
    ],
)
def test_webhook_admin_command_answers_in_text(webhook_admin_surface: WebhookAdminSurface, text: str, expected: str) -> None:
    """With nothing to list, for help, or for an unknown action, the invoker gets a text reply and no modal."""
    response = webhook_admin_surface.sre(text)

    assert response.status == 200
    assert expected in only_reply(webhook_admin_surface)
    assert webhook_admin_surface.slack.client.calls_to("views_open") == []


@pytest.mark.parametrize("text", ["webhooks", "webhooks list"])
def test_webhook_admin_list_store_failure_replies_unavailable(webhook_admin_surface: WebhookAdminSurface, text: str) -> None:
    """When the store cannot be read the invoker gets the bilingual unavailable reply and no modal."""
    webhook_admin_surface.records.fail_reads("InternalServerError")

    webhook_admin_surface.sre(text)

    assert all(part in only_reply(webhook_admin_surface) for part in UNAVAILABLE)
    assert webhook_admin_surface.slack.client.calls_to("views_open") == []


# --- reveal -----------------------------------------------------------------


def test_webhook_admin_reveal_pushes_the_webhooks_url(webhook_admin_surface: WebhookAdminSurface) -> None:
    """Reveal pushes a view naming the webhook, its channel and its URL path, and changes nothing."""
    webhook_admin_surface.records.seed(name="notify prod alerts", channel=OTHER_CHANNEL)
    webhook_admin_surface.records.seed("decoy", name="decoy", channel=CHANNEL_ID)
    view = webhook_admin_surface.open("webhooks list")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=True))

    (pushed,) = webhook_admin_surface.slack.client.calls_to("views_push")
    text = view_text(pushed["view"])
    assert pushed["trigger_id"] == CLICK_TRIGGER_ID
    assert "notify prod alerts" in text
    assert f"<#{OTHER_CHANNEL}>" in text
    assert text.endswith(f"/hook/{WEBHOOK_ID}")
    assert webhook_admin_surface.records.is_active()
    assert webhook_admin_surface.posts() == []


def test_webhook_admin_reveal_of_an_unknown_webhook_pushes_nothing(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A reveal button whose webhook no longer exists shows no URL."""
    webhook_admin_surface.records.seed()
    view = webhook_admin_surface.open("webhooks list")
    button = {**webhook_button(view, WEBHOOK_ID, reveal=True), "value": "gone"}

    click(webhook_admin_surface, view, button)

    assert "/hook/" not in view_text(last_view(webhook_admin_surface.slack.client))


def test_webhook_admin_reveal_store_failure_pushes_unavailable(webhook_admin_surface: WebhookAdminSurface) -> None:
    """When the store cannot be read, reveal pushes the bilingual unavailable view instead of a URL."""
    webhook_admin_surface.records.seed()
    view = webhook_admin_surface.open("webhooks list")
    webhook_admin_surface.records.fail_reads("InternalServerError")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=True))

    (pushed,) = webhook_admin_surface.slack.client.calls_to("views_push")
    assert_unavailable(pushed["view"])
    assert "/hook/" not in view_text(pushed["view"])


# --- toggle -----------------------------------------------------------------


def test_webhook_admin_toggle_writes_state_on_a_record_that_holds_it(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A record holding ``state`` is toggled by it alone: the stale legacy flag is untouched, the revision bumped."""
    webhook_admin_surface.records.seed(name="notify prod alerts", channel=OTHER_CHANNEL, active=True, state="disabled")
    view = webhook_admin_surface.open("webhooks list")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))

    assert webhook_admin_surface.records.is_active()
    assert webhook_admin_surface.records.stored(WEBHOOK_ID, "state") == {"S": "active"}
    assert webhook_admin_surface.records.stored(WEBHOOK_ID, "active") == {"BOOL": True}
    assert webhook_admin_surface.records.stored(WEBHOOK_ID, "revision") == {"N": "1"}
    (notice,) = webhook_admin_surface.posts()
    assert "notify prod alerts has been enabled" in notice["text"]


def test_webhook_admin_toggle_bumps_the_revision_and_writes_no_state(webhook_admin_surface: WebhookAdminSurface) -> None:
    """Without ``state`` the legacy flag is flipped; no ``state`` is written, so a revert still reads the record."""
    webhook_admin_surface.records.seed(name="notify prod alerts", channel=OTHER_CHANNEL, active=True)
    view = webhook_admin_surface.open("webhooks list")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))

    assert not webhook_admin_surface.records.is_active()
    assert webhook_admin_surface.records.stored(WEBHOOK_ID, "state") is None
    assert webhook_admin_surface.records.stored(WEBHOOK_ID, "revision") == {"N": "1"}


@pytest.mark.parametrize(("active", "outcome"), [(True, "disabled"), (False, "enabled")])
def test_webhook_admin_toggle_flips_the_webhook_and_tells_its_channel(
    webhook_admin_surface: WebhookAdminSurface, active: bool, outcome: str
) -> None:
    """The press flips that webhook only, tells its own channel and refreshes the open list in place."""
    webhook_admin_surface.records.seed(name="notify prod alerts", channel=OTHER_CHANNEL, active=active)
    webhook_admin_surface.records.seed("decoy", name="decoy", channel=CHANNEL_ID, active=active)
    view = webhook_admin_surface.open("webhooks list")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))

    assert webhook_admin_surface.records.is_active() is not active
    assert webhook_admin_surface.records.is_active("decoy") is active
    (notice,) = webhook_admin_surface.posts()
    assert notice["channel"] == OTHER_CHANNEL
    assert f"notify prod alerts has been {outcome}" in notice["text"]
    (updated,) = webhook_admin_surface.slack.client.calls_to("views_update")
    assert updated["view_id"] == VIEW_ID
    assert listed(updated["view"], ["notify prod alerts", "decoy"]) == ["notify prod alerts", "decoy"]


def test_webhook_admin_toggle_twice_restores_the_webhook(webhook_admin_surface: WebhookAdminSurface) -> None:
    """The refreshed list carries a working button: pressing it again restores the webhook."""
    webhook_admin_surface.records.seed()
    view = webhook_admin_surface.open("webhooks list")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))
    refreshed = last_view(webhook_admin_surface.slack.client)
    click(webhook_admin_surface, refreshed, webhook_button(refreshed, WEBHOOK_ID, reveal=False))

    assert webhook_admin_surface.records.is_active()
    assert len(webhook_admin_surface.posts()) == 2


def test_webhook_admin_toggle_keeps_a_channel_list_on_its_channel(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A list opened for one channel still shows only that channel after a toggle."""
    webhook_admin_surface.records.seed(name="here", channel=CHANNEL_ID)
    webhook_admin_surface.records.seed("there", name="there", channel=OTHER_CHANNEL)
    view = webhook_admin_surface.open("webhooks")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))

    assert listed(last_view(webhook_admin_surface.slack.client), ["here", "there"]) == ["here"]


def test_webhook_admin_toggle_of_an_unknown_webhook_changes_nothing(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A button whose webhook no longer exists changes no webhook and posts nothing."""
    webhook_admin_surface.records.seed()
    view = webhook_admin_surface.open("webhooks list")
    button = {**webhook_button(view, WEBHOOK_ID, reveal=False), "value": "gone"}

    click(webhook_admin_surface, view, button)

    assert webhook_admin_surface.records.ids() == [WEBHOOK_ID]
    assert webhook_admin_surface.records.is_active()
    assert webhook_admin_surface.posts() == []


@pytest.mark.parametrize("failing", ["fail_reads", "fail_writes"])
def test_webhook_admin_toggle_store_failure_shows_unavailable(webhook_admin_surface: WebhookAdminSurface, failing: str) -> None:
    """When the store cannot be read or written, the list becomes the unavailable view and no notice is posted."""
    webhook_admin_surface.records.seed()
    view = webhook_admin_surface.open("webhooks list")
    getattr(webhook_admin_surface.records, failing)("InternalServerError")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))

    (updated,) = webhook_admin_surface.slack.client.calls_to("views_update")
    assert updated["view_id"] == VIEW_ID
    assert_unavailable(updated["view"])
    assert webhook_admin_surface.records.is_active()
    assert webhook_admin_surface.posts() == []


# --- paging -----------------------------------------------------------------


def test_webhook_admin_paging_walks_the_list_and_returns_to_the_start(webhook_admin_surface: WebhookAdminSurface) -> None:
    """Five enabled webhooks show four, then the fifth, then the first four again, in the same view."""
    names = seed_active(webhook_admin_surface, 5)

    first = webhook_admin_surface.open("webhooks list")
    click(webhook_admin_surface, first, paging_button(webhook_admin_surface, first))
    second = last_view(webhook_admin_surface.slack.client)
    click(webhook_admin_surface, second, paging_button(webhook_admin_surface, second))
    third = last_view(webhook_admin_surface.slack.client)

    assert [listed(view, names) for view in (first, second, third)] == [names[:4], names[4:], names[:4]]
    updates = webhook_admin_surface.slack.client.calls_to("views_update")
    assert [call["view_id"] for call in updates] == [VIEW_ID, VIEW_ID]
    assert webhook_admin_surface.posts() == []


def test_webhook_admin_paging_keeps_a_channel_list_on_its_channel(webhook_admin_surface: WebhookAdminSurface) -> None:
    """The next page of one channel's list holds only that channel's webhooks."""
    names = seed_active(webhook_admin_surface, 5)
    webhook_admin_surface.records.seed("there", name="there", channel=OTHER_CHANNEL)
    view = webhook_admin_surface.open("webhooks")

    click(webhook_admin_surface, view, paging_button(webhook_admin_surface, view))

    assert listed(last_view(webhook_admin_surface.slack.client), [*names, "there"]) == names[4:]


def test_webhook_admin_paging_store_failure_shows_unavailable(webhook_admin_surface: WebhookAdminSurface) -> None:
    """When the store cannot be read, the list becomes the unavailable view."""
    seed_active(webhook_admin_surface, 5)
    view = webhook_admin_surface.open("webhooks list")
    webhook_admin_surface.records.fail_reads("InternalServerError")

    click(webhook_admin_surface, view, paging_button(webhook_admin_surface, view))

    (updated,) = webhook_admin_surface.slack.client.calls_to("views_update")
    assert updated["view_id"] == VIEW_ID
    assert_unavailable(updated["view"])


# --- behaviour decisions/webhooks.md ends -----------------------------------
# TODO(TASK-37.6.2): delete each of these tests with the behaviour it pins.


def test_legacy_only_webhook_admin_any_user_creates_reveals_and_toggles(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A user who holds no role or permission creates, reveals and toggles a webhook.

    decisions/webhooks.md (Two planes, control plane) ends this: the admin surface requires a
    permission and denies by default.
    """
    stranger = {"user": {"id": "U0STRANGER", "username": "stranger"}}
    form = webhook_admin_surface.open("webhooks create")
    answers = {input_block(form, "plain_text_input"): "stranger hook"}

    webhook_admin_surface.slack.interaction({**submission_payload(form, answers), **stranger})
    (webhook_id,) = webhook_admin_surface.records.ids()
    view = webhook_admin_surface.open("webhooks list")
    webhook_admin_surface.slack.interaction({**click_payload(view, webhook_button(view, webhook_id, reveal=True)), **stranger})
    webhook_admin_surface.slack.interaction({**click_payload(view, webhook_button(view, webhook_id, reveal=False)), **stranger})

    (private,) = webhook_admin_surface.slack.client.calls_to("chat_postEphemeral")
    (pushed,) = webhook_admin_surface.slack.client.calls_to("views_push")
    assert private["user"] == "U0STRANGER"
    assert view_text(pushed["view"]).endswith(f"/hook/{webhook_id}")
    assert not webhook_admin_surface.records.is_active(webhook_id)


def test_legacy_only_webhook_admin_create_asks_for_no_owner(webhook_admin_surface: WebhookAdminSurface) -> None:
    """The form asks for a name, a channel and a type only, and a name alone is enough to create a webhook.

    decisions/webhooks.md (Instance model) ends this: every instance has a required owner.
    """
    view = webhook_admin_surface.open("webhooks create")

    webhook_admin_surface.slack.interaction(submission_payload(view, {input_block(view, "plain_text_input"): "unowned hook"}))

    assert len(view_elements(view)) == 3
    assert len(webhook_admin_surface.records.ids()) == 1


@pytest.mark.parametrize(("answers", "expected"), [({}, "alert"), ({"hook_type": "info"}, "info")])
def test_legacy_only_webhook_admin_create_chooses_a_type(
    webhook_admin_surface: WebhookAdminSurface, answers: dict[str, str], expected: str
) -> None:
    """The creator picks the alert or info type, alert unless changed, and the webhook keeps it.

    decisions/webhooks.md (Instance model) ends this: the type is retired into the sender kinds'
    event types and the destinations.
    """
    submit_create_form(webhook_admin_surface, name="typed hook", **answers)

    (webhook_id,) = webhook_admin_surface.records.ids()
    assert webhook_admin_surface.records.hook_type(webhook_id) == expected


def test_legacy_only_webhook_admin_form_type_select_is_only_acked(webhook_admin_surface: WebhookAdminSurface) -> None:
    """Picking a type in the form does nothing until the form is submitted; it ends with the type itself."""
    assert_select_is_only_acked(webhook_admin_surface, "static_select", "info")


def test_legacy_only_webhook_admin_list_shows_the_stored_counters(webhook_admin_surface: WebhookAdminSurface) -> None:
    """Each listed webhook shows the invocation and acknowledgement counts stored on it.

    decisions/webhooks.md (Observability) ends this: the counts are metrics, not stored values.
    """
    webhook_admin_surface.records.seed(invocations=41, acknowledgements=7)

    view = webhook_admin_surface.open("webhooks list")

    details = " ".join(item["text"] for block in view["blocks"] if block["type"] == "context" for item in block["elements"])
    assert "41 invocations" in details
    assert "7 acknowledged" in details
