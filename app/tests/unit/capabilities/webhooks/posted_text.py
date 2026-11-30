"""Post a channel message through the real Slack poster over a recording client."""

import json
from typing import Any

from capabilities.webhooks.adapters.slack import SlackDeliveryPoster
from capabilities.webhooks.domain.kinds import Destination
from capabilities.webhooks.domain.messages import ChannelMessage
from contracts.workplace import WorkplaceSystem


class _Client:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def chat_postMessage(self, **arguments: Any) -> dict[str, Any]:  # noqa: N802 - the SDK's name
        self.calls.append(arguments)
        return {"ts": "1.2"}

    async def users_lookupByEmail(self, **_: Any) -> dict[str, Any]:  # noqa: N802 - the SDK's name
        return {}


async def posted(message: ChannelMessage) -> str:
    """The blocks and text Slack would receive, as one searchable string."""
    client = _Client()
    poster = SlackDeliveryPoster(writes=client, reads=client, tenant="T1", lookups_per_message=10)
    result = await poster.post(Destination(WorkplaceSystem.SLACK, "T1", "C1"), message)
    assert result.is_success
    (call,) = client.calls
    return json.dumps({"blocks": call["blocks"], "text": call["text"]}, ensure_ascii=False)
