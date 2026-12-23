"""Provisioned-content contract: the kind a plugin registers, the file model every kind extends, the read port.

A kind is one family of files an owning plugin reads from the content root, laid out as
``<root>/<owner>/<name>/[<folder>/...]<id>.yaml`` (decisions/provisioned-content.md). The
file model is the untrusted-input boundary for those files; what the loader hands consumers
is the frozen item the kind's ``build`` returns.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

CONTENT_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
CONTENT_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
# A plugin's entry-point name may be dotted, as in "incident.response".
CONTENT_OWNER_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[-.][a-z0-9]+)*$")
# Directory names under the content root that are never an owner: the generated schemas and the examples.
RESERVED_OWNERS = frozenset({"schemas", "examples"})
# The names and namespaces of the entity envelope: the lowercase subset of what Kubernetes and Backstage accept.
ENTITY_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:[-_.]+[a-z0-9]+)*$")
ENTITY_NAMESPACE_PATTERN = re.compile(r"^[a-z0-9]+(?:-+[a-z0-9]+)*$")
ENTITY_PART_MAX_LENGTH = 63


class ContentDocument(BaseModel):
    """The fields every provisioned file carries; a kind's file model extends it.

    The loader checks ``kind`` against the file's directory and ``version`` against the
    kind's supported versions before the rest of the model is validated.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str = Field(description="The owner and kind name the file belongs to, as '<owner>/<kind>'.")
    version: int = Field(description="The version of the kind's file format.")
    id: str = Field(
        pattern=CONTENT_ID_PATTERN.pattern,
        description="The item's identifier; it equals the file name without the .yaml extension.",
    )

    @property
    def file_name(self) -> str:
        """The file name the item must have, without its extension."""
        return self.id


class EntityMetadata(BaseModel):
    """The identifying part of an entity file; a kind's metadata model extends it."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    name: str = Field(
        pattern=ENTITY_NAME_PATTERN.pattern,
        max_length=ENTITY_PART_MAX_LENGTH,
        description="The entity's name; it equals the file name without the .yaml extension.",
    )
    namespace: str = Field(
        default="default",
        pattern=ENTITY_NAMESPACE_PATTERN.pattern,
        max_length=ENTITY_PART_MAX_LENGTH,
        description="The entity's namespace.",
    )


class EntityDocument(BaseModel):
    """The envelope of an entity file, as Kubernetes and Backstage write it; a kind's file model extends it.

    Fields the model does not name are ignored: the same format is read from a catalogue's API,
    which adds its own.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    api_version: str = Field(alias="apiVersion", description="The version of the entity format.")
    kind: str = Field(description="The kind of entity.")
    metadata: EntityMetadata

    @property
    def id(self) -> str:
        """The item's identifier within its content kind, ``<namespace>/<name>``: a name is unique per namespace only."""
        return f"{self.metadata.namespace}/{self.metadata.name}"

    @property
    def file_name(self) -> str:
        """The file name the item must have, without its extension."""
        return self.metadata.name


@dataclass(frozen=True)
class EntityHeader:
    """The envelope a content kind's files carry instead of ``kind``, ``version`` and ``id``.

    Attributes:
        api_versions: The ``apiVersion`` values the kind accepts.
        kind: The one ``kind`` value its files hold.
    """

    api_versions: frozenset[str]
    kind: str


@dataclass(frozen=True)
class ContentKind[M: ContentDocument | EntityDocument, T]:
    """One kind of provisioned content, registered by the plugin that consumes it.

    Attributes:
        owner: The registering plugin's name, a namespace so two plugins cannot collide.
        name: The kind's plural kebab name, the directory under the owner.
        model: The file model; it extends ``ContentDocument``, or ``EntityDocument`` with ``header``.
        build: Turns a validated file model into the frozen item consumers read.
        versions: The file format versions the kind accepts.
        required: Whether a deployment must provide at least one item.
        max_file_bytes: A file size limit lower than the instance ceiling, never higher.
        max_items: An item count limit lower than the instance ceiling, never higher.
        header: The entity envelope the files carry; None for the native header.
    """

    owner: str
    name: str
    model: type[M]
    build: Callable[[M], T]
    versions: frozenset[int] = frozenset({1})
    required: bool = False
    max_file_bytes: int | None = None
    max_items: int | None = None
    header: EntityHeader | None = None
    key: str = field(init=False)

    def __post_init__(self) -> None:
        """Refuse a kind that could not be told apart from the layout's own directories."""
        if not CONTENT_OWNER_PATTERN.fullmatch(self.owner) or self.owner in RESERVED_OWNERS:
            raise ValueError(f"owner {self.owner!r} must be a lowercase plugin name and not one of {sorted(RESERVED_OWNERS)}")
        if not CONTENT_NAME_PATTERN.fullmatch(self.name):
            raise ValueError(f"name {self.name!r} must be lowercase kebab")
        if not self.versions or any(version < 1 for version in self.versions):
            raise ValueError("versions must be a non-empty set of positive integers")
        if (self.max_file_bytes is not None and self.max_file_bytes < 1) or (self.max_items is not None and self.max_items < 1):
            raise ValueError("max_file_bytes and max_items must be positive when set")
        if issubclass(self.model, EntityDocument) is (self.header is None):
            raise ValueError("model must extend EntityDocument exactly when the kind declares an entity header")
        object.__setattr__(self, "key", f"{self.owner}/{self.name}")

    @property
    def id_field(self) -> str:
        """The field a problem with an item's identifier or file name is reported on."""
        return "id" if self.header is None else "metadata.name"


@dataclass(frozen=True)
class ContentProblem:
    """One thing wrong with the content; it names where, never the offending input."""

    kind: str
    file: str
    field: str
    message: str


class ContentLoadError(Exception):
    """Loading failed; ``problems`` lists every one found, so a deployment fixes them in one pass."""

    def __init__(self, problems: tuple[ContentProblem, ...]) -> None:
        super().__init__(f"{len(problems)} provisioned-content problem(s)")
        self.problems = problems


class ContentKindRegistrar(Protocol):
    """Registration boundary a plugin declares its content kinds through."""

    def register(self, kind: ContentKind[Any, Any]) -> None:
        """Register a kind; a second kind with the same owner and name is refused."""
        ...


class ContentCatalogue(Protocol):
    """Read port over the loaded content."""

    def items[T](self, kind: ContentKind[Any, T]) -> Mapping[str, T]:
        """Return the kind's items by id; empty when the deployment provides none."""
        ...
