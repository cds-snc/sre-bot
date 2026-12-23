"""Provisioned-content contracts (decisions/provisioned-content.md)."""

from contracts.content.kinds import (
    CONTENT_ID_PATTERN,
    CONTENT_NAME_PATTERN,
    CONTENT_OWNER_PATTERN,
    ENTITY_NAME_PATTERN,
    ENTITY_NAMESPACE_PATTERN,
    ENTITY_PART_MAX_LENGTH,
    RESERVED_OWNERS,
    ContentCatalogue,
    ContentDocument,
    ContentKind,
    ContentKindRegistrar,
    ContentLoadError,
    ContentProblem,
    EntityDocument,
    EntityHeader,
    EntityMetadata,
)

__all__ = [
    "CONTENT_ID_PATTERN",
    "CONTENT_NAME_PATTERN",
    "CONTENT_OWNER_PATTERN",
    "ENTITY_NAMESPACE_PATTERN",
    "ENTITY_NAME_PATTERN",
    "ENTITY_PART_MAX_LENGTH",
    "RESERVED_OWNERS",
    "ContentCatalogue",
    "ContentDocument",
    "ContentKind",
    "ContentKindRegistrar",
    "ContentLoadError",
    "ContentProblem",
    "EntityDocument",
    "EntityHeader",
    "EntityMetadata",
]
