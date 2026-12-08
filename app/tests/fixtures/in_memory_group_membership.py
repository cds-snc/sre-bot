"""An in-memory GroupMembership: members are listed per group, and the provider can be made unreadable."""

from collections.abc import Iterable, Sequence

from contracts.operations import OperationResult
from contracts.security import ActorReference
from contracts.security.membership import GroupReference


class InMemoryGroupMembership:
    """Answers from the (group, actor) pairs it holds; records each group it was asked about."""

    def __init__(self, members: Iterable[tuple[GroupReference, ActorReference]] = (), *, unreadable: bool = False) -> None:
        self._members = {(group, actor.identity) for group, actor in members}
        self.unreadable = unreadable
        self.asked: list[GroupReference] = []

    async def is_member(self, actor: ActorReference, groups: Sequence[GroupReference]) -> OperationResult[bool]:
        if self.unreadable:
            return OperationResult.transient_error("Group membership unreadable")
        for group in groups:
            self.asked.append(group)
            if (group, actor.identity) in self._members:
                return OperationResult.success(True)
        return OperationResult.success(False)
