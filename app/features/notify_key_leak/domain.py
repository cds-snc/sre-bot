"""A leak report, read from the sender's text in linear time, and what the response says about it.

The text is untrusted and holds a secret: it is read with fixed markers and no regular
expression (decisions/security.md Request limits), and the key is in no representation of a report.
"""

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from contracts.languages import MultilingualText
from contracts.workplace import WorkplaceSystem

MESSAGE_FIELD = "message"

_OPENING = "API Key with value token='"
_AFTER_TOKEN = "', type='"  # noqa: S105 -- a marker in the report's text, not a credential
_AFTER_TYPE = "' and source='"
_AFTER_SOURCE = "' has been detected in url='"
_CLOSING = "'!"

# GC Notify's documented key format: <prefix>-<key name>-<service id>-<secret>, both ids UUIDs.
_KEY_PREFIX = "gcntfy-"
_UUID_CHARS = 36


class Revocation(StrEnum):
    """GC Notify's confirmed answers. Not found covers any failed lookup there; already revoked is Notify's own word."""

    REVOKED = "revoked"
    ALREADY_REVOKED = "already_revoked"
    NOT_FOUND = "not_found"


class Outcome(StrEnum):
    """What an announcement says happened."""

    REVOKED = "revoked"
    ALREADY_REVOKED = "already_revoked"
    NOT_FOUND = "not_found"
    RETRYING = "retrying"
    REFUSED = "refused"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class LeakReport:
    """A reported key and where it was found; ``token`` is the key itself."""

    token: str = field(repr=False)
    type: str = field(repr=False)
    source: str = field(repr=False)
    url: str = field(repr=False)

    @property
    def key_name(self) -> str | None:
        """The key's name, or None for a key of another shape, whose parts could be the secret."""
        parts = _key_parts(self.token)
        return None if parts is None else self._shown(parts[0])

    @property
    def service_id(self) -> str | None:
        """The id of the service the key belongs to, or None for a key of another shape."""
        parts = _key_parts(self.token)
        return None if parts is None else self._shown(parts[1])

    @property
    def location(self) -> str | None:
        """Where the key was found, or None when unknown or when it holds the key."""
        return self._shown(self.url)

    def _shown(self, value: str) -> str | None:
        secret = self.token[-_UUID_CHARS:]
        return value if value and secret not in value else None


@dataclass(frozen=True)
class Conversation:
    """Where the outcome is announced: a workplace reference, never a bare channel id."""

    system: WorkplaceSystem
    tenant: str
    conversation_id: str


@dataclass(frozen=True)
class Announcement:
    """The outcome, worded in the conversation's languages."""

    conversation: Conversation
    title: MultilingualText
    body: MultilingualText


def parse_report(text: str) -> LeakReport | None:
    """Return the report in ``text``, or None when it does not read as one."""
    _, opened, rest = text.partition(_OPENING)
    token, after_token, rest = rest.partition(_AFTER_TOKEN)
    kind, after_type, rest = rest.partition(_AFTER_TYPE)
    source, after_source, rest = rest.partition(_AFTER_SOURCE)
    url, closed, _ = rest.partition(_CLOSING)
    if not (opened and after_token and after_type and after_source and closed):
        return None
    if not token or any(character.isspace() for character in token):
        return None
    return LeakReport(token=token, type=kind, source=source, url=url)


def _key_parts(token: str) -> tuple[str, str] | None:
    """The name and the service id of a key in GC Notify's format, or None."""
    secret = token[-_UUID_CHARS:]
    service_id = token[-2 * _UUID_CHARS - 1 : -_UUID_CHARS - 1]
    head = token[: -2 * _UUID_CHARS - 1]
    if not (_is_uuid(secret) and _is_uuid(service_id) and token[-_UUID_CHARS - 1 : -_UUID_CHARS] == "-"):
        return None
    if not (head.startswith(_KEY_PREFIX) and head.endswith("-") and len(head) > len(_KEY_PREFIX) + 1):
        return None
    return head[len(_KEY_PREFIX) : -1], service_id


def _is_uuid(text: str) -> bool:
    if len(text) != _UUID_CHARS:
        return False
    try:
        return str(uuid.UUID(text)) == text.lower()
    except ValueError:
        return False
