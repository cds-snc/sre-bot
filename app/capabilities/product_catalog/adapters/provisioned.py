"""The bot's own product files as the product catalogue (decisions/product-catalog.md)."""

from capabilities.product_catalog.api import EntityRef, Product, ProductCatalog
from capabilities.product_catalog.schemas import PRODUCT_KINDS
from contracts.content import ContentCatalogue
from contracts.operations import OperationResult, OperationStatus
from contracts.operations.codes import ErrorCode


class ProvisionedProductCatalog(ProductCatalog):
    """Answers from the files loaded at startup; it does no I/O and cannot fail."""

    def __init__(self, content: ContentCatalogue) -> None:
        self._content = content

    async def list_products(self) -> OperationResult[tuple[Product, ...]]:
        """Return the products of every file in reference order."""
        products = (product for kind in PRODUCT_KINDS for product in self._content.items(kind).values())
        return OperationResult.success(tuple(sorted(products, key=lambda product: str(product.ref))))

    async def get_product(self, ref: EntityRef) -> OperationResult[Product]:
        """Return the product of the file with this kind, namespace and name, or ``NOT_FOUND``."""
        for kind in PRODUCT_KINDS:
            product = self._content.items(kind).get(f"{ref.namespace}/{ref.name}")
            if product is not None and product.ref == ref:
                return OperationResult.success(product)
        return OperationResult.error(OperationStatus.NOT_FOUND, "No such product", ErrorCode.NOT_FOUND)
