"""Sender kinds and webhook instances, as the frozen values the engines read.

A sender kind is provisioned content (decisions/webhooks.md Content rules): which deliveries
it matches, which fields it extracts and how the event is worded. A webhook instance is one
endpoint, managed content: its protocol, the ordered kinds it tries and where it posts.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from jsonpath import JSONPath
from liquid import Template

from capabilities.webhooks.domain.events import EventType, JsonDocument, Scalar
from contracts.workplace import WorkplaceSystem


class ConditionOp(StrEnum):
    """The closed set of condition operators; content holds no regular expression."""

    EQUALS = "equals"
    IN = "in"
    EXISTS = "exists"
    STARTS_WITH = "starts_with"
    CONTAINS = "contains"


class GroupMode(StrEnum):
    """How a group combines its conditions."""

    ALL = "all"
    ANY = "any"


@dataclass(frozen=True)
class Condition:
    """One test of the decoded payload: a singular path, an operator and its operand."""

    path: JSONPath
    op: ConditionOp
    value: Scalar | tuple[Scalar, ...]


@dataclass(frozen=True)
class ConditionGroup:
    """Conditions combined with all or any, nested at most to the configured depth."""

    mode: GroupMode
    items: tuple[Condition | ConditionGroup, ...]


class FieldType(StrEnum):
    """The types an extracted field may have."""

    STRING = "string"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    STRING_LIST = "string_list"
    URL = "url"


@dataclass(frozen=True)
class FieldSpec:
    """One field the kind extracts: its name, singular path, type and whether it must be present.

    With ``json_path``, ``path`` selects a string holding JSON and ``json_path`` the value inside it.
    """

    name: str
    path: JSONPath
    type: FieldType
    required: bool = False
    allowed_hosts: frozenset[str] = frozenset()
    json_path: JSONPath | None = None


@dataclass(frozen=True)
class LocalizedTemplate:
    """One template per supported language for the bot's wording."""

    templates: Mapping[str, Template]

    def __post_init__(self) -> None:
        object.__setattr__(self, "templates", MappingProxyType(dict(self.templates)))


@dataclass(frozen=True)
class LinkSpec:
    """A link under a fixed per-language label: from a url field, or from a url template.

    Exactly one of ``field`` and ``url`` is set. A template's rendered URL is used only when its
    host is one of ``allowed_hosts``, so payload text never picks the host.
    """

    label: LocalizedTemplate
    field: str | None = None
    url: Template | None = None
    allowed_hosts: frozenset[str] = frozenset()


@dataclass(frozen=True)
class AlertSpec:
    """Templates for an alert's status, severity and dedup key."""

    status: Template | None = None
    severity: Template | None = None
    dedup_key: Template | None = None


@dataclass(frozen=True)
class SenderKind:
    """Which event a delivery is and how to word it.

    A kind with ``suppress`` set matches and posts nothing; ``handler`` names a code
    handler a plugin registers; ``mentions`` turns email addresses in the text into
    mentions on platforms that have them. A ``sensitive`` kind's payload holds a secret: only
    its handler receives the event, no post shows payload text, and the stored envelope is
    emptied once the item is done.
    """

    id: str
    event_type: EventType
    match: ConditionGroup
    fields: tuple[FieldSpec, ...] = ()
    title: LocalizedTemplate | None = None
    summary: LocalizedTemplate | None = None
    details: Template | None = None
    links: tuple[LinkSpec, ...] = ()
    alert: AlertSpec | None = None
    handler: str | None = None
    suppress: bool = False
    mentions: bool = False
    sensitive: bool = False


class AuthTier(StrEnum):
    """How an instance's deliveries are authenticated during the caller migration."""

    LEGACY = "legacy"
    MONITOR = "monitor"
    ENFORCE = "enforce"


# The closed set of wire protocols an instance may declare; the ingress route serves exactly these.
AWS_SNS_PROTOCOL = "aws_sns"
PASSTHROUGH_PROTOCOL = "legacy_slack_json"
PROTOCOLS = frozenset({AWS_SNS_PROTOCOL, PASSTHROUGH_PROTOCOL})
# Protocols that verify no sender: a kind that names a handler never runs on them.
UNSIGNED_PROTOCOLS = frozenset({PASSTHROUGH_PROTOCOL})

_PERSON_ENTITY = "user:"


@dataclass(frozen=True)
class TeamConversation:
    """A team's conversation in a workplace system: the owner's contact, never a person's address."""

    system: WorkplaceSystem
    tenant: str
    conversation_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.system, WorkplaceSystem):
            raise ValueError(f"system must be a WorkplaceSystem member, got {self.system!r}")
        for name in ("tenant", "conversation_id"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must not be blank")


@dataclass(frozen=True)
class Owner:
    """The team that owns an instance, and its team conversation (decisions/webhooks.md 5b).

    ``team`` is a team identifier, for example a catalogue group reference; an email address or a
    user entity reference names a person and is refused (decisions/people-and-accounts.md).
    """

    team: str
    contact: TeamConversation

    def __post_init__(self) -> None:
        if not self.team.strip():
            raise ValueError("team must not be blank")
        if "@" in self.team or self.team.strip().lower().startswith(_PERSON_ENTITY):
            raise ValueError("team names a team, never a person")
        if not isinstance(self.contact, TeamConversation):
            raise ValueError("contact must be a team conversation")


@dataclass(frozen=True)
class Destination:
    """Where an instance posts, and whether triage consumers apply to its alerts.

    A workplace reference, never a bare vendor id (decisions/workplace-systems.md rule 4):
    the system picks the poster and, with the tenant, names the conversation the language
    policy is asked about.
    """

    system: WorkplaceSystem
    tenant: str
    conversation_id: str
    triage: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.system, WorkplaceSystem):
            raise ValueError(f"system must be a WorkplaceSystem member, got {self.system!r}")
        for name in ("tenant", "conversation_id"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must not be blank")


class InstanceState(StrEnum):
    """Whether an instance takes deliveries; a disabled one answers 404."""

    ACTIVE = "active"
    DISABLED = "disabled"


# The stored attribute holding an instance's InstanceState; once written it decides over the legacy
# ``active`` flag (decisions/webhooks.md Migration).
STATE_ATTRIBUTE = "state"
# The stored attribute counting changes to what an admin reads: absent reads as 0, and every writer of
# such an attribute adds 1 (decisions/webhooks.md 5b).
REVISION_ATTRIBUTE = "revision"


@dataclass(frozen=True)
class WebhookInstance:
    """One endpoint: its protocol, the sender kinds it tries in order, and its destinations.

    ``instance_ref`` is the internal, non-secret id that logs, metrics and buttons carry;
    the URL token never appears here. No ``owner`` means unclaimed: the contact is then the
    destination channel (decisions/webhooks.md 5b). ``topic_arns`` is the SNS allowlist: empty means none
    until the instance is backfilled (decisions/security.md Webhooks).
    """

    instance_ref: str
    name: str
    owner: Owner | None
    auth_tier: AuthTier
    protocol: str
    sender_kinds: tuple[str, ...]
    destinations: tuple[Destination, ...] = field(default=())
    state: InstanceState = InstanceState.ACTIVE
    topic_arns: tuple[str, ...] = field(default=())


def resolve_kinds(
    instance: WebhookInstance, kinds: Mapping[str, SenderKind], *, max_kinds: int
) -> tuple[tuple[SenderKind, ...], tuple[str, ...]]:
    """Return the instance's kinds in the order they are tried, and the ids it names that are skipped.

    Sensitive kinds come first, each group in the declared order, so no order an instance
    declares lets another kind post what a sensitive one would have kept. A stored instance is
    untrusted content: an unknown id, a repeated id or ids past ``max_kinds`` are reported,
    never raised (decisions/managed-content.md).
    """
    known = [kinds[kind_id] for kind_id in dict.fromkeys(instance.sender_kinds) if kind_id in kinds]
    resolved = sorted(known, key=lambda kind: not kind.sensitive)[:max_kinds]
    unplaced = {kind.id for kind in resolved}
    skipped: list[str] = []
    for kind_id in instance.sender_kinds:
        if kind_id in unplaced:
            unplaced.remove(kind_id)
        else:
            skipped.append(kind_id)
    return tuple(resolved), tuple(skipped)


def first_match(kinds: Sequence[SenderKind], document: JsonDocument) -> SenderKind | None:
    """Return the first kind, in the given order, whose conditions hold for ``document``."""
    for kind in kinds:
        if _holds(kind.match, document):
            return kind
    return None


def _holds(item: Condition | ConditionGroup, document: JsonDocument) -> bool:
    if isinstance(item, ConditionGroup):
        results = (_holds(child, document) for child in item.items)
        return all(results) if item.mode is GroupMode.ALL else any(results)
    found = item.path.match(document)
    if item.op is ConditionOp.EXISTS:
        return (found is not None) is item.value
    if found is None:
        return False
    actual = found.obj
    match item.op:
        case ConditionOp.EQUALS:
            return _same(actual, item.value)
        case ConditionOp.IN:
            return isinstance(item.value, tuple) and any(_same(actual, option) for option in item.value)
        case ConditionOp.STARTS_WITH:
            return isinstance(actual, str) and isinstance(item.value, str) and actual.startswith(item.value)
        case ConditionOp.CONTAINS:
            if isinstance(actual, str):
                return isinstance(item.value, str) and item.value in actual
            return isinstance(actual, list) and any(_same(element, item.value) for element in actual)
    return False


def _same(actual: object, expected: object) -> bool:
    """Compare as JSON does: a boolean never equals a number."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    return actual == expected
