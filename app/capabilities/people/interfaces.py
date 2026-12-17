"""The Protocols the people service depends on, implemented in adapters/."""

from typing import Protocol

from capabilities.people.domain import SlackMember
from contracts.operations.result import OperationResult


class SlackMembers(Protocol):
    """The configured Slack workspace's users, read in full."""

    async def list_members(self) -> OperationResult[list[SlackMember]]:
        """Every user of the workspace, deleted and invited ones included; an error result when any page fails."""
        ...
