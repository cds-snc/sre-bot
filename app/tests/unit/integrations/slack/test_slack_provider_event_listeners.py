"""Unit tests for Slack event listeners registered on the provider, through real Bolt dispatch.

A real slack_bolt App (built with the library's own constructor, authorized for
one workspace, running listeners inline) replaces the provider's bootstrap, so
``initialize_app`` attaches the registered listeners exactly as at boot. Legacy
listeners are attached with ``app.event`` after ``initialize_app``, in the order
the host uses for the legacy modules. Events are JSON Events API callbacks. Each
listener records its name and the reaction it was invoked for, so the assertions
show which listener Bolt ran.
"""

import json
from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import SecretStr
from slack_bolt import App, BoltRequest

from integrations.slack.formatter import SlackBlockKitFormatter
from integrations.slack.provider import SlackPlatformProvider
from integrations.slack.settings import SlackSettings
from tests.factories.slack_bolt import TEAM_ID, USER_ID, InlineExecutor, authorize_single_workspace, unpatched_app_init

pytestmark = pytest.mark.unit

ADDED = "reaction_added"
REMOVED = "reaction_removed"


@pytest.fixture
def bolt_app(monkeypatch: pytest.MonkeyPatch) -> App:
    monkeypatch.setattr(App, "__init__", unpatched_app_init())
    app = App(authorize=authorize_single_workspace, request_verification_enabled=False, listener_executor=InlineExecutor())
    monkeypatch.setattr("integrations.slack.provider.LegacySlackBootstrap", lambda: SimpleNamespace(create_app=lambda **_: app))
    monkeypatch.setattr("integrations.slack.provider.SocketModeHandler", lambda app, token, logger=None: SimpleNamespace(app=app))
    return app


@pytest.fixture
def provider(bolt_app: App) -> SlackPlatformProvider:
    settings = SimpleNamespace(app_token=SecretStr("xapp-test"), bot_token=SecretStr("xoxb-test"))
    return SlackPlatformProvider(settings=cast(SlackSettings, settings), formatter=SlackBlockKitFormatter())


def recorder(name: str, calls: list[tuple[str, str]]) -> Any:
    def listener(ack: Any, body: dict[str, Any]) -> None:
        ack()
        calls.append((name, body["event"]["reaction"]))

    return listener


def send(app: App, event_type: str, reaction: str = "floppy_disk") -> int:
    body = {
        "type": "event_callback",
        "team_id": TEAM_ID,
        "event_id": "Ev0001",
        "event": {
            "type": event_type,
            "user": USER_ID,
            "reaction": reaction,
            "item": {"type": "message", "channel": "C0INCIDENT", "ts": "1760000300.000100"},
            "event_ts": "1760000400.000100",
        },
    }
    return app.dispatch(BoltRequest(body=json.dumps(body), headers={"content-type": ["application/json"]})).status


def listener(**_: Any) -> None:
    """Stand-in event listener."""


def test_each_event_type_reaches_its_own_listener(provider: SlackPlatformProvider, bolt_app: App) -> None:
    calls: list[tuple[str, str]] = []
    provider.register_event(ADDED, recorder("added", calls))
    provider.register_event(REMOVED, recorder("removed", calls))
    assert provider.initialize_app().is_success

    assert send(bolt_app, ADDED) == 200
    assert send(bolt_app, REMOVED) == 200

    assert calls == [("added", "floppy_disk"), ("removed", "floppy_disk")]


def test_a_registered_listener_runs_ahead_of_a_legacy_listener(provider: SlackPlatformProvider, bolt_app: App) -> None:
    """Only the registered listener runs, even where the legacy one has a matcher for the event."""
    calls: list[tuple[str, str]] = []
    provider.register_event(ADDED, recorder("registered", calls))
    assert provider.initialize_app().is_success
    bolt_app.event(ADDED, matchers=[lambda event: event["reaction"] == "floppy_disk"])(recorder("legacy", calls))
    bolt_app.event(ADDED)(recorder("legacy fallback", calls))

    assert send(bolt_app, ADDED) == 200
    assert send(bolt_app, ADDED, "eyes") == 200

    assert calls == [("registered", "floppy_disk"), ("registered", "eyes")]


def test_an_unregistered_event_type_still_reaches_a_legacy_listener(provider: SlackPlatformProvider, bolt_app: App) -> None:
    calls: list[tuple[str, str]] = []
    provider.register_event(ADDED, recorder("registered", calls))
    assert provider.initialize_app().is_success
    bolt_app.event(REMOVED)(recorder("legacy", calls))

    assert send(bolt_app, REMOVED) == 200

    assert calls == [("legacy", "floppy_disk")]


def test_a_second_listener_for_an_event_type_is_refused(provider: SlackPlatformProvider) -> None:
    provider.register_event(ADDED, listener)

    with pytest.raises(ValueError, match=ADDED):
        provider.register_event(ADDED, listener)


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_event_type_is_refused(provider: SlackPlatformProvider, blank: str) -> None:
    with pytest.raises(ValueError, match="blank"):
        provider.register_event(blank, listener)


def test_registration_after_startup_is_refused(provider: SlackPlatformProvider) -> None:
    assert provider.initialize_app().is_success

    with pytest.raises(RuntimeError, match=ADDED):
        provider.register_event(ADDED, listener)


def test_an_event_type_shares_no_namespace_with_actions_and_views(provider: SlackPlatformProvider) -> None:
    provider.register_block_action("demo.feature.edit", listener)
    provider.register_view_submission("demo.feature.edit", listener)

    provider.register_event("demo.feature.edit", listener)
