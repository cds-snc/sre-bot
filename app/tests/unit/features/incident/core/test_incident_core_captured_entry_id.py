"""Behavior tests for captured_entry_id, the id of a captured message's timeline entry.

Pure: no store and no stub. The id must be the same for every capture of a
message, so a re-capture finds its key taken and a removal finds it without a read.
"""

from dataclasses import replace
from uuid import UUID, uuid5

import pytest

from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.timeline_items import TIMELINE_NAMESPACE, captured_entry_id
from features.incident.core.domain import MessageReference

pytestmark = pytest.mark.unit

MESSAGE = MessageReference(
    system=WorkplaceSystem.SLACK, tenant="T0SLACK", conversation_id="C0INCIDENT", message_id="1760536800.000100"
)


def test_the_id_is_a_uuid5_over_system_tenant_conversation_and_message_id() -> None:
    """The derivation is stored data: a change would orphan every captured entry's key."""
    expected = uuid5(TIMELINE_NAMESPACE, "slack|T0SLACK|C0INCIDENT|1760536800.000100")

    assert captured_entry_id(MESSAGE) == str(expected)
    assert UUID(captured_entry_id(MESSAGE)).version == 5


def test_a_recapture_derives_the_same_id_whatever_its_link() -> None:
    """The url is a hint only, so a capture with another link, or none, is the same entry."""
    assert captured_entry_id(replace(MESSAGE, url="https://example.slack.com/archives/C0INCIDENT/p1")) == captured_entry_id(
        MESSAGE
    )


@pytest.mark.parametrize(
    "change",
    [
        {"system": WorkplaceSystem.GOOGLE},
        {"tenant": "T0OTHER"},
        {"conversation_id": "C0OTHER"},
        {"message_id": "1760536800.000200"},
    ],
)
def test_another_system_tenant_conversation_or_message_is_another_entry(change: dict[str, object]) -> None:
    """A message id is unique only inside its conversation, tenant and system."""
    assert captured_entry_id(replace(MESSAGE, **change)) != captured_entry_id(MESSAGE)
