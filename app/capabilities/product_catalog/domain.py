"""Product catalogue domain types: entity references, products and their contacts.

Frozen dataclasses only. A product is a role an entity plays: a component (one deployable
service) or a system (several components run as one service), named by its entity reference
(decisions/product-catalog.md).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

from capabilities.oncall.api import ScheduleReference
from contracts.content import ENTITY_NAME_PATTERN, ENTITY_NAMESPACE_PATTERN, ENTITY_PART_MAX_LENGTH
from contracts.workplace import WorkplaceSystem

COMPONENT = "component"
SYSTEM = "system"
GROUP = "group"
DEFAULT_NAMESPACE = "default"

_KIND = re.compile(r"^[a-z][a-z0-9]*$")


@dataclass(frozen=True)
class EntityRef:
    """One entity of a catalogue, written ``<kind>:<namespace>/<name>`` in lowercase.

    The three parts together are the key: a component and a system may share a name.
    """

    kind: str
    namespace: str
    name: str

    def __post_init__(self) -> None:
        parts = ((self.kind, _KIND), (self.namespace, ENTITY_NAMESPACE_PATTERN), (self.name, ENTITY_NAME_PATTERN))
        if not all(len(part) <= ENTITY_PART_MAX_LENGTH and pattern.fullmatch(part) for part, pattern in parts):
            raise ValueError("not an entity reference of the form <kind>:<namespace>/<name>")

    def __str__(self) -> str:
        return f"{self.kind}:{self.namespace}/{self.name}"

    @classmethod
    def parse(cls, text: str, *, kind: str = "", namespace: str = DEFAULT_NAMESPACE) -> Self:
        """Read ``[<kind>:][<namespace>/]<name>`` in any case; a missing part takes the caller's default.

        Raises:
            ValueError: The text is malformed, or names no kind and the caller gave none. The
                message never repeats the text.
        """
        head, colon, rest = text.lower().rpartition(":")
        space, slash, name = rest.rpartition("/")
        return cls(head if colon else kind, space if slash else namespace, name)


@dataclass(frozen=True)
class ChatGroup:
    """A group of people on a chat platform, such as a Slack user group."""

    system: WorkplaceSystem
    tenant: str
    id: str


type Contact = ScheduleReference | ChatGroup
"""Who to bring in besides the on-call people: a schedule's current people, or a chat group."""


@dataclass(frozen=True)
class Product:
    """A product as its catalogue file describes it.

    Attributes:
        ref: The entity reference, the product's key.
        names: The product's name in each supported language.
        owner: The team that owns it, a reference the catalogue does not resolve.
        system: The system a component belongs to; it may have no file here.
        on_call: The schedule of who responds to its incidents, if it has one.
        contacts: Who to bring in besides them, in the file's order.
    """

    ref: EntityRef
    names: Mapping[str, str]
    owner: EntityRef
    system: EntityRef | None
    on_call: ScheduleReference | None
    contacts: tuple[Contact, ...]

    def name(self, language: str) -> str:
        """Return the product's name in a supported language (an IETF tag such as ``fr-FR``)."""
        return self.names[language]
