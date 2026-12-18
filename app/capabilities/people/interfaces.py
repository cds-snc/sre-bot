"""The Protocols the people service depends on, implemented in adapters/."""

from typing import Protocol

from capabilities.people.domain import DeliveryFailure, SlackMember, SlackReader
from contracts.operations.result import OperationResult


class SlackMembers(Protocol):
    """The configured Slack workspace's users, read in full."""

    async def list_members(self) -> OperationResult[list[SlackMember]]:
        """Every user of the workspace, deleted and invited ones included; an error result when any page fails."""
        ...


class DirectMessages(Protocol):
    """Slack direct messages from the bot: who a user is, and a message to them; every refusal is classified, never raised."""

    async def reader(self, user_id: str) -> SlackReader | DeliveryFailure:
        """The user with their locale and whether Slack still has them, or why Slack would not say."""
        ...

    async def send(self, user_id: str, text: str) -> DeliveryFailure | None:
        """Send ``text`` in the bot's direct message with the user; ``None`` once Slack accepted it."""
        ...
