"""Behaviour tests for the Slack member listing adapter over a fake asynchronous Slack Web API client.

The fake client answers ``users.list`` from pages of user objects shaped like Slack's, keyed by the
cursor it was given, and records each call, so a test observes the paging (cursor, page size), the
mapping of each user object to a ``SlackMember`` (the key, the bot, guest, invited and external
flags) and that a failed page fails the whole listing rather than returning part of it.
"""

from collections.abc import Callable
from typing import Any, cast

import pytest
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.async_slack_response import AsyncSlackResponse

from capabilities.people.adapters.slack import SlackWorkspaceMembers
from capabilities.people.domain import SlackMember, SlackMembership
from contracts.operations import OperationStatus

pytestmark = pytest.mark.unit


def _user(user_id: str, **fields: Any) -> dict[str, Any]:
    profile = {"email": f"{user_id.lower()}@example.test", "real_name": f"Name {user_id}"} | fields.pop("profile", {})
    return {"id": user_id, "team_id": "T0001", "is_email_confirmed": True, "profile": profile} | fields


def _response(body: dict[str, Any], status: int = 200, headers: dict[str, Any] | None = None) -> AsyncSlackResponse:
    return AsyncSlackResponse(
        client=None,
        http_verb="POST",
        api_url="https://slack.com/api/users.list",
        req_args={},
        data=body,
        headers=headers or {},
        status_code=status,
    )


class FakeClient:
    """Answers users.list from pages keyed by cursor ('' for the first); a page may be an exception to raise."""

    def __init__(self, pages: dict[str, Any]) -> None:
        self.pages = pages
        self.calls: list[dict[str, Any]] = []

    async def users_list(self, **arguments: Any) -> AsyncSlackResponse:
        self.calls.append(arguments)
        page = self.pages[arguments.get("cursor") or ""]
        if isinstance(page, Exception):
            raise page
        return _response(page)


def _factory(client: FakeClient) -> Callable[[], AsyncWebClient]:
    return lambda: cast(AsyncWebClient, client)


def _page(users: list[dict[str, Any]], next_cursor: str = "") -> dict[str, Any]:
    return {"ok": True, "members": users, "response_metadata": {"next_cursor": next_cursor}}


async def test_every_page_is_read_by_cursor_at_200_users_a_page() -> None:
    client = FakeClient({"": _page([_user("U1")], "c2"), "c2": _page([_user("U2")])})

    result = await SlackWorkspaceMembers(_factory(client)).list_members()

    assert result.is_success
    assert [member.user_id for member in result.data or []] == ["U1", "U2"]
    assert client.calls == [{"limit": 200}, {"cursor": "c2", "limit": 200}]


async def test_a_user_object_maps_to_a_member_with_its_flags() -> None:
    users = [
        _user("U1", profile={"display_name": "ada", "real_name": "Ada L"}),
        _user("U2", is_restricted=True),
        _user("U3", is_ultra_restricted=True, is_restricted=True),
        _user("U4", is_invited_user=True),
        _user("U5", is_stranger=True),
        _user("U6", is_external=True),
        _user("U7", deleted=True),
        _user("U8", is_email_confirmed=False),
        _user("U9", is_app_user=True),
    ]
    client = FakeClient({"": _page(users)})

    members = {member.user_id: member for member in (await SlackWorkspaceMembers(_factory(client)).list_members()).data or []}

    assert members["U1"] == SlackMember(
        user_id="U1", team_id="T0001", display_name="Ada L", email="u1@example.test", email_confirmed=True
    )
    assert members["U2"].membership is SlackMembership.GUEST and members["U3"].membership is SlackMembership.GUEST
    assert members["U4"].membership is SlackMembership.INVITED
    assert members["U5"].stranger and members["U6"].stranger
    assert members["U7"].deleted and not members["U8"].email_confirmed
    assert members["U9"].membership is SlackMembership.MEMBER and not members["U9"].bot


@pytest.mark.parametrize(
    "user",
    [
        _user("B1", is_bot=True),
        _user("B2", is_workflow_bot=True),
        _user("B3", profile={"bot_id": "B0BOT"}),
        _user("USLACKBOT"),
    ],
)
async def test_bots_workflow_bots_bot_profiles_and_slackbot_are_bots(user: dict[str, Any]) -> None:
    client = FakeClient({"": _page([user])})

    (member,) = (await SlackWorkspaceMembers(_factory(client)).list_members()).data or []

    assert member.bot


async def test_an_enterprise_user_is_keyed_by_its_org_wide_id_and_carries_its_enterprise() -> None:
    user = _user("U1", enterprise_user={"id": "W1", "enterprise_id": "E0001", "teams": ["T0001"]})
    client = FakeClient({"": _page([user])})

    (member,) = (await SlackWorkspaceMembers(_factory(client)).list_members()).data or []

    assert (member.user_id, member.enterprise_id) == ("W1", "E0001")


async def test_a_failed_page_fails_the_whole_listing_with_its_classified_status() -> None:
    limited = SlackApiError("ratelimited", _response({"ok": False, "error": "ratelimited"}, 429, {"Retry-After": "30"}))
    client = FakeClient({"": _page([_user("U1")], "c2"), "c2": limited})

    result = await SlackWorkspaceMembers(_factory(client)).list_members()

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.data is None


async def test_a_timeout_or_dropped_connection_is_a_transient_failure() -> None:
    client = FakeClient({"": TimeoutError()})

    result = await SlackWorkspaceMembers(_factory(client)).list_members()

    assert result.status is OperationStatus.TRANSIENT_ERROR
