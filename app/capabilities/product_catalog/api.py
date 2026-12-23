"""Public surface of the product catalogue: its Protocol, domain types and provider function.

Features and capabilities import this module only (decisions/plugin-architecture.md). The
catalogue holds the products that have an on-call schedule or a contact, not every product of
the organisation, so a reference it does not hold is an ordinary answer. The reads are
asynchronous and return an ``OperationResult`` because an external catalogue may answer them.
"""

from typing import Protocol

from capabilities.product_catalog.domain import ChatGroup, Contact, EntityRef, Product
from contracts.operations import OperationResult
from contracts.services import ServiceResolver

__all__ = ["ChatGroup", "Contact", "EntityRef", "Product", "ProductCatalog", "build_product_catalog"]


class ProductCatalog(Protocol):
    """The products the bot knows, by entity reference."""

    async def list_products(self) -> OperationResult[tuple[Product, ...]]:
        """Return every product, ordered by its written reference; empty when none is provided."""
        ...

    async def get_product(self, ref: EntityRef) -> OperationResult[Product]:
        """Return one product; ``NOT_FOUND`` when the catalogue does not hold it, or no longer does.

        A record that stores a reference keeps the product's name beside it, so it can still be
        shown once the product has left the catalogue.
        """
        ...


def build_product_catalog(services: ServiceResolver) -> ProductCatalog:
    """Return the catalogue for an entry point's service scope."""
    from capabilities.product_catalog.providers import build_product_catalog as build  # noqa: PLC0415 - adapters import this module

    return build(services)
