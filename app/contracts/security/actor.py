"""The actor reference: who called, named the way the authority that vouched for them names them.

A user actor is the platform account of decisions/people-and-accounts.md: for a
Backstage caller the platform is Backstage, the tenant is the trusted issuer and
the account id is the user entity ref the token carries in sub. The entry point
resolves that account to a person and sets the reference's person link, the
"unlinked marker" of decisions/platform-entrypoints.md; an (issuer, subject)
stored before then stays resolvable through the account's link. The display
email is the IdP-asserted email claim: for display, the membership lookup until
people are resolved, and an account's first sso_email match; never a key.
"""

from dataclasses import dataclass, field
from enum import StrEnum


class PersonLinkState(StrEnum):
    """What the entry point knows of the person behind a caller."""

    LINKED = "linked"
    INACTIVE = "inactive"
    UNLINKED = "unlinked"
    UNRESOLVED = "unresolved"


class UnresolvedReason(StrEnum):
    """Why a caller is unresolved: resolution is off, or the people records could not be read."""

    DISABLED = "disabled"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class PersonLink:
    """The person behind a caller: linked to an active person, linked to an inactive one, unlinked, or unresolved.

    A consumer that grants access by person reads ``active_person_id`` and denies anything else;
    unresolved is a failure to know, never a verdict, so such a consumer fails closed on it
    (decisions/security.md). A link is ``flagged`` while its basis no longer holds and SRE has not
    resolved it: it keeps its person for display and audit but names no active person.
    """

    state: PersonLinkState
    person_id: str | None = None
    reason: UnresolvedReason | None = None
    flagged: bool = False

    def __post_init__(self) -> None:
        names_person = self.state in (PersonLinkState.LINKED, PersonLinkState.INACTIVE)
        if names_person != (self.person_id is not None):
            raise ValueError("a person id is given exactly when the caller is linked, active or not")
        if (self.state is PersonLinkState.UNRESOLVED) != (self.reason is not None):
            raise ValueError("a reason is given exactly when the caller is unresolved")
        if self.flagged and not names_person:
            raise ValueError("only a link to a person can be flagged")

    @classmethod
    def linked(cls, person_id: str, *, flagged: bool = False) -> PersonLink:
        """The caller is an active person; ``flagged`` while the link awaits SRE."""
        return cls(PersonLinkState.LINKED, person_id, flagged=flagged)

    @classmethod
    def inactive(cls, person_id: str, *, flagged: bool = False) -> PersonLink:
        """The caller's account is linked to a person who is no longer active; ``flagged`` while the link awaits SRE."""
        return cls(PersonLinkState.INACTIVE, person_id, flagged=flagged)

    @classmethod
    def unlinked(cls) -> PersonLink:
        """The caller's account is linked to no person."""
        return cls(PersonLinkState.UNLINKED)

    @classmethod
    def unresolved(cls, reason: UnresolvedReason) -> PersonLink:
        """Whether the caller is a person is not known."""
        return cls(PersonLinkState.UNRESOLVED, reason=reason)

    @property
    def active_person_id(self) -> str | None:
        """The person's id when the caller is linked to an active person by an unflagged link; else ``None``."""
        return self.person_id if self.state is PersonLinkState.LINKED and not self.flagged else None


NOT_RESOLVED = PersonLink.unresolved(UnresolvedReason.DISABLED)
"""The person link of a reference no entry point resolved."""


class ActorKind(StrEnum):
    """Whether the caller is a person's account or a workload."""

    USER = "user"
    MACHINE = "machine"


@dataclass(frozen=True, slots=True)
class ActorReference:
    """A caller, identified by (kind, issuer, subject); equality and hashing ignore everything else.

    issuer is the authority that vouched for the subject (a token's iss), and a
    subject is unique only within its issuer. ``email_verified`` is the token's
    claim as given, ``None`` when it carries none. ``person`` is what the entry
    point resolved.
    """

    kind: ActorKind
    issuer: str
    subject: str
    display_email: str | None = field(default=None, compare=False)
    email_verified: bool | None = field(default=None, compare=False)
    person: PersonLink = field(default=NOT_RESOLVED, compare=False)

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
