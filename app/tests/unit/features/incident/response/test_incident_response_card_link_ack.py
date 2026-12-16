"""The incident card's link buttons are acknowledged and do nothing else.

Slack sends an interaction payload for a button that opens a URL too, and shows the
person a warning when the app does not acknowledge it (Slack Block Kit reference,
button element). The test registers the card's listeners on the shared fake
registrar and presses each link button with a recording ``ack``.
"""

from typing import Any

import pytest

from features.incident.response.entrypoints.slack_card import (
    CARD_MEET_ACTION_ID,
    CARD_REPORT_ACTION_ID,
    register_card,
)
from tests.factories.slack import FakeSlackRegistrar

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("action_id", [CARD_REPORT_ACTION_ID, CARD_MEET_ACTION_ID])
def test_a_link_button_press_is_acknowledged(action_id: str) -> None:
    registrar = FakeSlackRegistrar()
    register_card(registrar)
    acks: list[Any] = []

    registrar.block_actions[action_id](ack=lambda *args, **kwargs: acks.append(args))

    assert len(acks) == 1


def test_the_card_actions_are_named_for_the_plugin() -> None:
    registrar = FakeSlackRegistrar()

    register_card(registrar)

    assert sorted(registrar.block_actions) == sorted([CARD_REPORT_ACTION_ID, CARD_MEET_ACTION_ID])
    assert all(action_id.startswith("incident.response.card.") for action_id in registrar.block_actions)
