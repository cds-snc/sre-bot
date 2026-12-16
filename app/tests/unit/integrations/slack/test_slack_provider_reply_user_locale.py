"""The reply interface's per-user language lookup, ``SlackPlatformProvider.reply.user_locale``.

Slack's interaction payloads name no language, so a view opened from a button takes the
person's language from ``users.info`` with ``include_locale`` (decisions/i18n.md: a per-user
lookup only through a contract). The Web client is a ``MagicMock`` answering ``users_info``;
the assertions read the returned result and the call's arguments. The locale is returned as
Slack names it: matching it to a supported language is the language policy's job.
"""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from pydantic import SecretStr
from slack_sdk.errors import SlackApiError
from slack_sdk.web.slack_response import SlackResponse

from integrations.slack.provider import SlackPlatformProvider

pytestmark = pytest.mark.unit


def _provider(client: Any | None) -> SlackPlatformProvider:
    settings = SimpleNamespace(app_token=SecretStr("xapp-test"), bot_token=SecretStr("xoxb-test"))
    provider = SlackPlatformProvider(settings=settings)
    provider._client = client
    return provider


def _slack_error(code: str) -> SlackApiError:
    response = SlackResponse(
        client=None,
        http_verb="POST",
        api_url="https://slack.com/api/users.info",
        req_args={},
        data={"ok": False, "error": code},
        headers={},
        status_code=200,
    )
    return SlackApiError(f"The request to the Slack API failed. (error: {code})", response)


def test_the_locale_slack_names_for_the_user_is_returned_as_is() -> None:
    client = MagicMock()
    client.users_info.return_value = {"ok": True, "user": {"id": "U0CLICKER", "locale": "fr-CA"}}

    result = _provider(client).reply.user_locale(user_id="U0CLICKER")

    assert result.is_success
    assert result.data == "fr-CA"
    client.users_info.assert_called_once_with(user="U0CLICKER", include_locale=True)


def test_a_user_without_a_locale_is_an_error() -> None:
    client = MagicMock()
    client.users_info.return_value = {"ok": True, "user": {"id": "U0CLICKER"}}

    result = _provider(client).reply.user_locale(user_id="U0CLICKER")

    assert not result.is_success


def test_a_refused_lookup_is_an_error_carrying_slacks_code() -> None:
    client = MagicMock()
    client.users_info.side_effect = _slack_error("user_not_found")

    result = _provider(client).reply.user_locale(user_id="U0GONE")

    assert not result.is_success
    assert result.error_code is not None
