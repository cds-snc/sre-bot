"""The actor reference: who called, named the way the authority that vouched for them names them.

A user actor is the platform account of decisions/people-and-accounts.md: for a
Backstage caller the platform is Backstage, the tenant is the trusted issuer and
the account id is the user entity ref the token carries in sub. The people
capability resolves that account to a person and will add an optional person id
to this reference, so an (issuer, subject) stored before then stays resolvable
through the account's link. The display email is the IdP-asserted email claim:
for display and, until people are resolved, the membership lookup; never a key.
"""

from dataclasses import dataclass, field
from enum import StrEnum


class ActorKind(StrEnum):
    """Whether the caller is a person's account or a workload."""

    USER = "user"
    MACHINE = "machine"


@dataclass(frozen=True, slots=True)
class ActorReference:
    """A caller, identified by (kind, issuer, subject); equality and hashing ignore the display email.

    issuer is the authority that vouched for the subject (a token's iss), and a
    subject is unique only within its issuer.
    """

    kind: ActorKind
    issuer: str
    subject: str
    display_email: str | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if not self.issuer:
            raise ValueError("an actor reference needs a non-empty issuer")
        if not self.subject:
            raise ValueError("an actor reference needs a non-empty subject")

    @property
    def identity(self) -> tuple[ActorKind, str, str]:
        """The key a caller is stored and compared by."""
        return (self.kind, self.issuer, self.subject)


# The issuer of a Slack user: the workspace their user id belongs to (decisions/people-and-accounts.md).
SLACK_ACTOR_ISSUER_PREFIX = "slack:"


def slack_actor_reference(*, team_id: str, user_id: str) -> ActorReference:
    """The actor reference of a Slack user: issued by their own workspace, the user id as subject.

    A Slack user id is unique only within its workspace, so the workspace names the issuer; until
    the people capability resolves accounts to persons, this pair is the stored key.
    """
    if not team_id:
        raise ValueError("a Slack actor needs the id of the user's own workspace")
    return ActorReference(kind=ActorKind.USER, issuer=f"{SLACK_ACTOR_ISSUER_PREFIX}{team_id}", subject=user_id)
