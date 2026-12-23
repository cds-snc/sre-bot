"""The product files: Backstage Component and System entities, validated and built into products.

The format is Backstage's (decisions/product-catalog.md), so the same models can read its
catalogue API later. What Backstage has no field for is an annotation under ``sre-bot/``; an
unknown one is refused, since a misspelt field would silently leave a product without its
on-call people. A message never repeats a value: the validator's output is public.
"""

from collections.abc import Callable
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from capabilities.oncall.api import SCHEDULE_SYSTEMS, ScheduleReference
from capabilities.product_catalog.domain import GROUP, SYSTEM, ChatGroup, Contact, EntityRef, Product
from contracts.content import ContentKind, EntityDocument, EntityHeader, EntityMetadata
from contracts.workplace import WorkplaceSystem

OWNER = "product-catalog"
API_VERSIONS = frozenset({"backstage.io/v1alpha1", "backstage.io/v1beta1"})
ANNOTATION_PREFIX = "sre-bot/"

_CHAT_GROUPS = {f"{WorkplaceSystem.SLACK.value}-group": WorkplaceSystem.SLACK}

_Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _schedule(text: str) -> ScheduleReference:
    """Read ``<system>:<id>``, the system one the on-call capability knows."""
    system, _, reference = text.partition(":")
    if system not in SCHEDULE_SYSTEMS or not _is_id(reference):
        raise ValueError(f"must be <system>:<schedule id>, the system one of {', '.join(sorted(SCHEDULE_SYSTEMS))}")
    return ScheduleReference(system=system, id=reference)


def _contact(line: str) -> Contact:
    """Read one contact: a schedule, or ``<platform>-group:<tenant>/<id>``."""
    prefix, _, reference = line.partition(":")
    if prefix not in _CHAT_GROUPS:
        return _schedule(line)
    tenant, _, group = reference.partition("/")
    if not _is_id(tenant) or not _is_id(group) or "/" in group:
        raise ValueError(f"must be {prefix}:<tenant>/<group id>")
    return ChatGroup(system=_CHAT_GROUPS[prefix], tenant=tenant, id=group)


def _is_id(text: str) -> bool:
    """Whether the text can be a vendor's id: opaque, so only blanks are refused."""
    return bool(text) and not any(character.isspace() for character in text)


def _contacts(text: str) -> tuple[Contact, ...]:
    """Read one contact per line; blank lines are skipped, a repeated contact is refused."""
    contacts = tuple(_contact(line.strip()) for line in text.splitlines() if line.strip())
    if not contacts:
        raise ValueError("must hold at least one contact")
    if len(set(contacts)) != len(contacts):
        raise ValueError("holds the same contact twice")
    return contacts


def _checked(read: Callable[[str], object]) -> Callable[[str | None], str | None]:
    """Turn a reader into a field check that keeps the text as written."""

    def check(text: str | None) -> str | None:
        if text is not None:
            read(text)
        return text

    return check


class ProductAnnotations(BaseModel):
    """The bot's own fields; every other annotation is accepted and not read."""

    model_config = ConfigDict(extra="allow", frozen=True)

    title_en: _Name = Field(alias="sre-bot/title-en-US", description="The product's name in English.")
    title_fr: _Name = Field(alias="sre-bot/title-fr-FR", description="The product's name in French.")
    on_call: str | None = Field(
        default=None,
        alias="sre-bot/on-call",
        description="The schedule of who responds to its incidents, as <system>:<schedule id>.",
    )
    contacts: str | None = Field(
        default=None,
        alias="sre-bot/contacts",
        description="Who to bring in besides the on-call people, one per line: <system>:<schedule id> or slack-group:<tenant>/<group id>.",
    )

    _check_on_call = field_validator("on_call")(_checked(_schedule))
    _check_contacts = field_validator("contacts")(_checked(_contacts))

    @model_validator(mode="after")
    def _known_and_reachable(self) -> Self:
        unknown = sorted(key for key in self.model_extra or {} if key.startswith(ANNOTATION_PREFIX))
        if unknown:
            raise ValueError(f"unknown field: {', '.join(unknown)}")
        if self.on_call is None and self.contacts is None:
            raise ValueError("a product needs an on-call schedule or at least one contact")
        return self


class ProductMetadata(EntityMetadata):
    """The product's name in the catalogue and the bot's fields."""

    annotations: ProductAnnotations


class SystemSpec(BaseModel):
    """What the bot reads of a system."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    owner: str = Field(description="The team that owns the product, as a group reference such as group:<namespace>/<team>.")

    @field_validator("owner")
    @classmethod
    def _a_team(cls, owner: str) -> str:
        if EntityRef.parse(owner, kind=GROUP).kind != GROUP:
            raise ValueError("must name a team (a group), never a person")
        return owner


class ComponentSpec(SystemSpec):
    """What the bot reads of a component."""

    system: str | None = Field(default=None, description="The system the component belongs to; it needs no file here.")

    @field_validator("system")
    @classmethod
    def _a_system(cls, system: str | None) -> str | None:
        if system is not None and EntityRef.parse(system, kind=SYSTEM).kind != SYSTEM:
            raise ValueError("must name a system")
        return system


class SystemFile(EntityDocument):
    """A product made of several components, as a Backstage System."""

    kind: Literal["System"]
    metadata: ProductMetadata
    spec: SystemSpec


class ComponentFile(EntityDocument):
    """A product that is one deployable service, as a Backstage Component."""

    kind: Literal["Component"]
    metadata: ProductMetadata
    spec: ComponentSpec


def build_product(file: ComponentFile | SystemFile) -> Product:
    """Build the product a validated file describes; short references take the file's own namespace."""
    namespace, annotations = file.metadata.namespace, file.metadata.annotations
    system = file.spec.system if isinstance(file.spec, ComponentSpec) else None
    return Product(
        ref=EntityRef(file.kind.lower(), namespace, file.metadata.name),
        names={"en-US": annotations.title_en, "fr-FR": annotations.title_fr},
        owner=EntityRef.parse(file.spec.owner, kind=GROUP, namespace=namespace),
        system=None if system is None else EntityRef.parse(system, kind=SYSTEM, namespace=namespace),
        on_call=None if annotations.on_call is None else _schedule(annotations.on_call),
        contacts=() if annotations.contacts is None else _contacts(annotations.contacts),
    )


COMPONENTS: ContentKind[ComponentFile, Product] = ContentKind(
    owner=OWNER, name="components", model=ComponentFile, build=build_product, header=EntityHeader(API_VERSIONS, "Component")
)
SYSTEMS: ContentKind[SystemFile, Product] = ContentKind(
    owner=OWNER, name="systems", model=SystemFile, build=build_product, header=EntityHeader(API_VERSIONS, "System")
)
PRODUCT_KINDS: tuple[ContentKind[Any, Product], ...] = (COMPONENTS, SYSTEMS)
