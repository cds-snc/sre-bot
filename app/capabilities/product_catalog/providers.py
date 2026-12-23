"""Provider of the product catalogue: the bot's own product files, read from the loaded content."""

from capabilities.product_catalog.adapters.provisioned import ProvisionedProductCatalog
from capabilities.product_catalog.api import ProductCatalog
from contracts.content import ContentCatalogue
from contracts.services import ServiceResolver


def build_product_catalog(services: ServiceResolver) -> ProductCatalog:
    """Build the catalogue over the content loaded at startup."""
    return ProvisionedProductCatalog(services.get(ContentCatalogue))
