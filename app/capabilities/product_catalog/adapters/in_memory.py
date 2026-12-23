"""In-memory product catalogue for consumer tests."""

from collections.abc import Iterable

from capabilities.product_catalog.api import EntityRef, Product, ProductCatalog
from contracts.operations import OperationResult, OperationStatus
from contracts.operations.codes import ErrorCode


class InMemoryProductCatalog(ProductCatalog):
    """A catalogue over the given products; it honours the ``ProductCatalog`` contract."""

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._products = {product.ref: product for product in sorted(products, key=lambda product: str(product.ref))}

    async def list_products(self) -> OperationResult[tuple[Product, ...]]:
        """Return the products in reference order."""
        return OperationResult.success(tuple(self._products.values()))

    async def get_product(self, ref: EntityRef) -> OperationResult[Product]:
        """Return the product, or ``NOT_FOUND``."""
        product = self._products.get(ref)
        if product is None:
            return OperationResult.error(OperationStatus.NOT_FOUND, "No such product", ErrorCode.NOT_FOUND)
        return OperationResult.success(product)
