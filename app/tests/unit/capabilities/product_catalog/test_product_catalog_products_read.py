"""The ProductCatalog contract, run over the provisioned adapter and the in-memory fake alike."""

from collections.abc import Callable
from pathlib import Path

import pytest
import svcs

from capabilities.product_catalog.adapters.in_memory import InMemoryProductCatalog
from capabilities.product_catalog.api import EntityRef, ProductCatalog, build_product_catalog
from capabilities.product_catalog.schemas import COMPONENTS, SYSTEMS
from contracts.content import ContentCatalogue
from contracts.operations import OperationStatus
from contracts.operations.codes import ErrorCode
from tests.unit.capabilities.product_catalog.product_files import load_products, product_document, write_product

pytestmark = pytest.mark.unit

type Build = Callable[[Path], ProductCatalog]


def _provisioned(root: Path) -> ProductCatalog:
    with svcs.Registry() as registry:
        registry.register_value(ContentCatalogue, load_products(root))
        return build_product_catalog(svcs.Container(registry))


def _in_memory(root: Path) -> ProductCatalog:
    content = load_products(root)
    return InMemoryProductCatalog([*content.items(SYSTEMS).values(), *content.items(COMPONENTS).values()])


@pytest.fixture(params=[_provisioned, _in_memory], ids=["provisioned", "in-memory"])
def build(request: pytest.FixtureRequest) -> Build:
    chosen: Build = request.param
    return chosen


async def test_every_file_is_a_product_listed_in_reference_order(build: Build, tmp_path: Path) -> None:
    """A component with a file of its own is listed beside the system it belongs to."""
    website = product_document("website")
    website["spec"]["system"] = "login"
    for document in (product_document("login", kind="System"), website, product_document("bot")):
        write_product(tmp_path, document)

    result = await build(tmp_path).list_products()

    assert result.is_success
    assert [str(product.ref) for product in result.data or ()] == [
        "component:default/bot",
        "component:default/website",
        "system:default/login",
    ]


async def test_a_product_is_read_by_its_full_reference(build: Build, tmp_path: Path) -> None:
    write_product(tmp_path, product_document("notify", kind="System", title_en_US="Notify system"))
    write_product(tmp_path, product_document("notify", title_en_US="Notify component"))
    catalog = build(tmp_path)

    system = await catalog.get_product(EntityRef.parse("system:default/notify"))
    component = await catalog.get_product(EntityRef.parse("Component:notify"))

    assert system.data is not None and system.data.name("en-US") == "Notify system"
    assert component.data is not None and component.data.name("en-US") == "Notify component"


async def test_one_name_in_two_namespaces_is_two_products(build: Build, tmp_path: Path) -> None:
    other = product_document("notify", title_en_US="Other Notify")
    other["metadata"]["namespace"] = "other"
    write_product(tmp_path, product_document("notify", title_en_US="Default Notify"))
    write_product(tmp_path, other, folder="other")
    catalog = build(tmp_path)

    first = await catalog.get_product(EntityRef.parse("component:default/notify"))
    second = await catalog.get_product(EntityRef.parse("component:other/notify"))

    assert first.data is not None and first.data.name("en-US") == "Default Notify"
    assert second.data is not None and second.data.name("en-US") == "Other Notify"


async def test_a_reference_the_catalogue_does_not_hold_is_not_found(build: Build, tmp_path: Path) -> None:
    result = await build(tmp_path).get_product(EntityRef.parse("system:default/gone"))

    assert (result.status, result.error_code) == (OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND)


async def test_without_any_file_the_catalogue_is_empty(build: Build, tmp_path: Path) -> None:
    result = await build(tmp_path).list_products()

    assert (result.is_success, result.data) == (True, ())


async def test_a_disabled_plugins_catalogue_is_empty() -> None:
    """With the plugin off no kind is registered, and a reader still gets an empty catalogue."""
    from infrastructure.content.in_memory import InMemoryContentCatalogue  # noqa: PLC0415 - only this case needs it

    with svcs.Registry() as registry:
        registry.register_value(ContentCatalogue, InMemoryContentCatalogue())
        result = await build_product_catalog(svcs.Container(registry)).list_products()

    assert result.data == ()
