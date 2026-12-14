"""SlackIncidentConversation.is_private: an answer that does not say whether the channel is private is a failure.

Runs the adapter over the ``stub_slack`` Web clients, whose ``conversations.info``
answers the channel's flags as given. A caller posts a public-channel reminder only on
a plain "public", so a missing or malformed flag must never read as one. The parity
suite holds the rules the fake shares.
"""

from collections.abc import Callable
from typing import Any

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.slack import SlackIncidentConversation
from features.incident.core.api import ConversationReference

pytestmark = pytest.mark.unit

TENANT = "T0SLACK"


@pytest.mark.parametrize("flags", [{}, {"is_private": None}, {"is_private": "false"}], ids=["missing", "null", "text"])
async def test_an_answer_without_a_plain_flag_is_an_invalid_response(
    stub_slack: Callable[..., Any], flags: dict[str, Any]
) -> None:
    stub = stub_slack({"C0CHAN": {"is_archived": False, "is_member": True, **flags}})
    adapter = SlackIncidentConversation(stub.reads, stub.writes, tenant=TENANT)

    answer = await adapter.is_private(ConversationReference(system=WorkplaceSystem.SLACK, tenant=TENANT, vendor_id="C0CHAN"))

    assert (answer.status, answer.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_RESPONSE)
