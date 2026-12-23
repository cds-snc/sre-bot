"""The product catalogue plugin: its hookimpls, register_requirements first.

The entry point names this module, not the package, so features may import
``capabilities.product_catalog.api`` while the plugin itself stays protected
(decisions/plugins.md). Registration is startup-driven and side effect free at import time.
"""

from capabilities.product_catalog.schemas import PRODUCT_KINDS
from contracts.content import ContentKindRegistrar
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement


@hookimpl
def register_requirements() -> list[Requirement]:
    """Declare no requirement: the bot's own files are the source, and none is needed to boot."""
    return []


@hookimpl
def register_content_kinds(registrar: ContentKindRegistrar) -> None:
    """Register the component and system files, optional: an instance may provide no product."""
    for kind in PRODUCT_KINDS:
        registrar.register(kind)
