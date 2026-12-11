"""Unit tests for the actor reference of a Slack user.

A Slack user id is unique only within the workspace it belongs to, so the workspace is the
issuer and the user id the subject; pure value checks, no fakes.
"""

import pytest

from contracts.security import ActorKind, slack_actor_reference

pytestmark = pytest.mark.unit


def test_a_slack_user_is_a_user_actor_issued_by_their_own_workspace() -> None:
    actor = slack_actor_reference(team_id="T0HOME", user_id="U0PERSON")

    assert actor.identity == (ActorKind.USER, "slack:T0HOME", "U0PERSON")
    assert actor.display_email is None


def test_the_same_user_id_in_another_workspace_is_another_actor() -> None:
    assert slack_actor_reference(team_id="T0HOME", user_id="U0PERSON") != slack_actor_reference(
        team_id="T0GUEST", user_id="U0PERSON"
    )


@pytest.mark.parametrize(("team_id", "user_id"), [("", "U0PERSON"), ("T0HOME", "")])
def test_a_missing_workspace_or_user_id_is_refused(team_id: str, user_id: str) -> None:
    with pytest.raises(ValueError):
        slack_actor_reference(team_id=team_id, user_id=user_id)
