"""What a product file may say, loaded through the plugin's kinds over a temporary content root.

A refused file is one problem naming the file and field; the value it held is never repeated,
because the validator's output is public.
"""

from pathlib import Path

import pytest

from capabilities.oncall.api import ScheduleReference
from capabilities.product_catalog.api import ChatGroup, EntityRef, Product
from capabilities.product_catalog.schemas import COMPONENTS, SYSTEMS, ProductAnnotations
from contracts.workplace import WorkplaceSystem
from infrastructure.i18n.models import Locale
from tests.unit.capabilities.product_catalog.product_files import load_products, only_problem, product_document, write_product

pytestmark = pytest.mark.unit

SECRET = "s3cr3t-value-never-logged"
ANNOTATIONS = "metadata.annotations"


def test_a_component_file_becomes_a_product(tmp_path: Path) -> None:
    document = product_document(contacts="rotations:website-help\nslack-group:T1/S1\n")
    document["spec"]["system"] = "example"
    write_product(tmp_path, document)

    assert load_products(tmp_path).items(COMPONENTS)["default/example-website"] == Product(
        ref=EntityRef("component", "default", "example-website"),
        names={"en-US": "Example", "fr-FR": "Exemple"},
        owner=EntityRef("group", "example-org", "example-team"),
        system=EntityRef("system", "default", "example"),
        on_call=ScheduleReference("opsgenie", "11111111-2222-3333-4444-555555555555"),
        contacts=(ScheduleReference("rotations", "website-help"), ChatGroup(WorkplaceSystem.SLACK, "T1", "S1")),
    )


def test_a_system_file_becomes_a_product_in_no_system(tmp_path: Path) -> None:
    write_product(tmp_path, product_document("example", kind="System"))

    product = load_products(tmp_path).items(SYSTEMS)["default/example"]

    assert (str(product.ref), product.system, product.contacts) == ("system:default/example", None, ())


def test_a_contact_without_an_on_call_schedule_is_enough(tmp_path: Path) -> None:
    write_product(tmp_path, product_document(on_call=None, contacts="slack-group:T1/S1"))

    assert load_products(tmp_path).items(COMPONENTS)["default/example-website"].on_call is None


def test_a_file_with_neither_a_schedule_nor_a_contact_is_refused(tmp_path: Path) -> None:
    problem = only_problem(tmp_path, product_document(on_call=None))

    assert (problem.file, problem.field) == ("product-catalog/components/example-website.yaml", ANNOTATIONS)


def test_fields_the_bot_does_not_read_are_accepted(tmp_path: Path) -> None:
    document = product_document()
    document["metadata"] |= {"title": "Ignored", "tags": ["python"], "links": [{"url": "https://example.com"}]}
    document["metadata"]["annotations"]["github.com/project-slug"] = "example-org/example-website"
    document["spec"]["dependsOn"] = ["resource:default/db"]
    write_product(tmp_path, document)

    assert load_products(tmp_path).items(COMPONENTS)["default/example-website"].name("en-US") == "Example"


def test_a_short_owner_and_system_take_the_files_own_namespace(tmp_path: Path) -> None:
    """Backstage resolves a reference without a namespace in the namespace of the entity holding it."""
    document = product_document()
    document["metadata"]["namespace"] = "example-org"
    document["spec"] |= {"owner": "example-team", "system": "example"}
    write_product(tmp_path, document)

    product = load_products(tmp_path).items(COMPONENTS)["example-org/example-website"]

    assert (str(product.owner), str(product.system)) == ("group:example-org/example-team", "system:example-org/example")


@pytest.mark.parametrize("language", ["title_en_US", "title_fr_FR"])
@pytest.mark.parametrize("value", [None, " "])
def test_a_missing_or_blank_language_is_refused(tmp_path: Path, language: str, value: str | None) -> None:
    problem = only_problem(tmp_path, product_document(**{language: value}))

    assert problem.field == f"{ANNOTATIONS}.sre-bot/{language.replace('_', '-')}"


def test_a_misspelt_field_of_the_bot_is_refused_by_its_name(tmp_path: Path) -> None:
    problem = only_problem(tmp_path, product_document(on_cal=SECRET))

    assert problem.field == ANNOTATIONS
    assert "sre-bot/on-cal" in problem.message
    assert SECRET not in problem.message


@pytest.mark.parametrize(
    "schedule",
    [f"unknown:{SECRET}", SECRET, "opsgenie:", f"opsgenie: {SECRET}", f"slack-group:T1/{SECRET}", f"rotations:{SECRET} x"],
)
def test_an_on_call_schedule_the_bot_cannot_read_is_refused(tmp_path: Path, schedule: str) -> None:
    problem = only_problem(tmp_path, product_document(on_call=schedule))

    assert problem.field == f"{ANNOTATIONS}.sre-bot/on-call"
    assert SECRET not in problem.message


@pytest.mark.parametrize(
    "contacts",
    [
        f"unknown:{SECRET}",
        f"slack-group:{SECRET}",
        "slack-group:/S1",
        "slack-group:T1/",
        "slack-group:T1/S1/S2",
        "rotations:a\nrotations:a",
        " \n ",
    ],
)
def test_a_contact_the_bot_cannot_read_is_refused(tmp_path: Path, contacts: str) -> None:
    problem = only_problem(tmp_path, product_document(contacts=contacts))

    assert problem.field == f"{ANNOTATIONS}.sre-bot/contacts"
    assert SECRET not in problem.message


@pytest.mark.parametrize("owner", [f"user:default/{SECRET}", f"component:{SECRET}", f"{SECRET}@example.com", "group:a/b/c", ""])
def test_an_owner_that_is_not_a_team_is_refused(tmp_path: Path, owner: str) -> None:
    document = product_document()
    document["spec"]["owner"] = owner

    problem = only_problem(tmp_path, document)

    assert problem.field == "spec.owner"
    assert SECRET not in problem.message


def test_a_system_reference_to_another_kind_is_refused(tmp_path: Path) -> None:
    document = product_document()
    document["spec"]["system"] = "component:default/other"

    assert only_problem(tmp_path, document).field == "spec.system"


def test_a_component_in_the_systems_folder_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "product-catalog" / "systems"
    write_product(tmp_path, product_document("example", kind="System"))
    text = (folder / "example.yaml").read_text(encoding="utf-8").replace("kind: System", "kind: Component")
    (folder / "example.yaml").write_text(text, encoding="utf-8")

    with pytest.raises(Exception, match="1 provisioned-content problem"):
        load_products(tmp_path)


def test_the_name_languages_are_the_supported_languages() -> None:
    """A language the app gains must be added to the file model, as to every catalogue."""
    aliases = {str(field.alias) for field in ProductAnnotations.model_fields.values()}

    assert {alias.removeprefix("sre-bot/title-") for alias in aliases if "title" in alias} == {locale.value for locale in Locale}
