"""The audit record shape (decisions/observability.md, Audit records).

An event names who acted (the actor's kind, issuer and subject, never an email), what they did
(a dotted action and its target), when (UTC), where (the surface, and the source address on the
HTTP API), the outcome with its registered error code, the request it belongs to and an optional reason.
It never carries a secret, a token or a payload. A malformed event is the emitter's programming
error, so construction raises ``ValueError``.
"""

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from contracts.operations.codes import ErrorCode
from contracts.security import ActorKind, ActorReference, is_permission_id

ELLIPSIS = "…"

# Default-ignorable code points outside the Cf category that render as blank or nothing.
_INVISIBLE_FILLERS = frozenset({"͏", "ᅟ", "ᅠ", "ㅤ", "ﾠ"})
_REMOVED_CATEGORIES = frozenset({"Cc", "Cf", "Cs"})


class AuditOutcome(StrEnum):
    """How the action ended: applied, refused before any change, or failed while changing."""

    APPLIED = "applied"
    REFUSED = "refused"
    FAILED = "failed"


class AuditSurface(StrEnum):
    """Where the action came from: the HTTP API, a chat surface, a scheduled job or an inbound webhook sender."""

    API = "api"
    CHAT = "chat"
    JOB = "job"
    WEBHOOK = "webhook"


@dataclass(frozen=True, slots=True)
class AuditCaller:
    """Who calls an audited service and from where: the actor, the surface and, on the HTTP API, the source address.

    A service that audits its writes takes one as its first argument, whichever binding called it
    (the API, a chat surface or a job); the request id comes from the bound log context.
    """

    actor: ActorReference
    surface: AuditSurface
    source_address: str | None = None

    def __post_init__(self) -> None:
        if self.source_address is not None and self.surface is not AuditSurface.API:
            raise ValueError("source_address is recorded only for the HTTP API surface")


# The issuer of a scheduled job's machine actor: the bot itself (decisions/observability.md, Audit records).
JOB_ACTOR_ISSUER = "sre-bot"


def entrypoint_caller(entry_point: str, source_address: str | None) -> AuditCaller:
    """The caller an entry point audits as when it acts on its own while serving a request.

    The bot's machine actor ``entrypoint:<name>`` on the API surface, with the requester's address:
    the record's target names the account the request came from, and the request id joins it to
    that request (decisions/observability.md).
    """
    name = entry_point.strip()
    if not name:
        raise ValueError("an entry point caller needs the entry point's name")
    return AuditCaller(
        actor=ActorReference(kind=ActorKind.MACHINE, issuer=JOB_ACTOR_ISSUER, subject=f"entrypoint:{name}"),
        surface=AuditSurface.API,
        source_address=source_address,
    )


def job_caller(job_name: str) -> AuditCaller:
    """The caller a scheduled job audits as: the bot's machine actor ``job:<job name>`` on the job surface."""
    name = job_name.strip()
    if not name:
        raise ValueError("a job caller needs a job name")
    return AuditCaller(
        actor=ActorReference(kind=ActorKind.MACHINE, issuer=JOB_ACTOR_ISSUER, subject=f"job:{name}"),
        surface=AuditSurface.JOB,
    )


@dataclass(frozen=True, slots=True)
class AuditTarget:
    """What the action was applied to: a kind, an id and, for versioned records, the revision written."""

    kind: str
    id: str
    revision: int | None = None

    def __post_init__(self) -> None:
        if not self.kind or not self.id:
            raise ValueError("an audit target needs a kind and an id")
        if self.revision is not None and self.revision < 0:
            raise ValueError("an audit target revision is never negative")


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """One audited action: actor, action, target, outcome, time, surface and its optional context."""

    actor: ActorReference
    action: str
    target: AuditTarget
    outcome: AuditOutcome
    surface: AuditSurface
    occurred_at: datetime
    error_code: ErrorCode | None = None
    reason: str | None = None
    source_address: str | None = None
    request_id: str | None = None

    def __post_init__(self) -> None:
        if not is_permission_id(self.action):
            raise ValueError(f"audit action {self.action!r} is not a lowercase dotted name")
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")
        object.__setattr__(self, "occurred_at", self.occurred_at.astimezone(UTC))
        if (self.outcome is AuditOutcome.APPLIED) != (self.error_code is None):
            raise ValueError("error_code is required on a refused or failed outcome and absent on an applied one")
        if self.error_code is not None:
            if self.error_code not in ErrorCode.__members__.values():
                raise ValueError(f"error_code {self.error_code!r} is not in the error-code registry")
            object.__setattr__(self, "error_code", ErrorCode(self.error_code))
        if self.source_address is not None and self.surface is not AuditSurface.API:
            raise ValueError("source_address is recorded only for the HTTP API surface")


def neutralise_reason(text: str, *, max_chars: int) -> str | None:
    """Return ``text`` as one line without hidden characters, capped at ``max_chars``; ``None`` when blank.

    Line breaks, tabs and Unicode separators collapse to one space so a reason can never forge a
    second log line (CWE-117); control, bidirectional and invisible characters are removed as
    decisions/webhooks.md neutralises extracted text.
    """
    normalised = unicodedata.normalize("NFC", text)
    spaced = "".join(" " if character.isspace() else character for character in normalised)
    kept = "".join(
        character
        for character in spaced
        if unicodedata.category(character) not in _REMOVED_CATEGORIES and character not in _INVISIBLE_FILLERS
    )
    line = " ".join(kept.split())
    if not line:
        return None
    return line if len(line) <= max_chars else line[: max_chars - 1] + ELLIPSIS
