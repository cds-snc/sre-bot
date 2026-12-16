"""Public surface of the managed content capability: a kind's declaration, its writer and their types.

Features and capabilities import this module only (decisions/plugin-architecture.md). A capability
that owns a managed kind declares one ``ManagedKind`` and builds its ``ManagedWriter`` with
``build_managed_writer``; every change of the kind goes through that writer, which authorizes,
validates, checks the set, appends a version and audits (decisions/managed-content.md).
"""

from capabilities.managed_content.domain import (
    MAX_VERSION,
    ExpiresAt,
    ExportedFile,
    ItemKey,
    ItemVersion,
    KeepVersions,
    ManagedKind,
    ObjectAccess,
    ObjectCheck,
    SetCheck,
    StoredVersion,
)
from capabilities.managed_content.providers import build_managed_writer
from capabilities.managed_content.service import ManagedWriter

__all__ = [
    "MAX_VERSION",
    "ExpiresAt",
    "ExportedFile",
    "ItemKey",
    "ItemVersion",
    "KeepVersions",
    "ManagedKind",
    "ManagedWriter",
    "ObjectAccess",
    "ObjectCheck",
    "SetCheck",
    "StoredVersion",
    "build_managed_writer",
]
