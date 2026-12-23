"""Entity references: read in Backstage's short and full forms, written in full and lowercase."""

import pytest

from capabilities.product_catalog.api import EntityRef

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("component:default/sre-bot", "component:default/sre-bot"),
        ("Component:Default/SRE-Bot", "component:default/sre-bot"),
        ("system:notify", "system:default/notify"),
        ("group:cds-snc/internal-sre", "group:cds-snc/internal-sre"),
    ],
)
def test_a_reference_is_written_in_full_and_lowercase(text: str, written: str) -> None:
    assert str(EntityRef.parse(text)) == written
    assert EntityRef.parse(written) == EntityRef.parse(text)


def test_missing_parts_take_the_defaults_the_caller_names() -> None:
    assert str(EntityRef.parse("team", kind="group", namespace="org")) == "group:org/team"


@pytest.mark.parametrize(
    "text", ["", "sre-bot", "component:", "component:a/b/c", "a:b:c", "component:default/", "component:/x", "x y:z"]
)
def test_a_malformed_or_kindless_reference_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="entity reference"):
        EntityRef.parse(text)


def test_a_component_and_a_system_of_one_name_are_two_references() -> None:
    assert EntityRef.parse("component:notify") != EntityRef.parse("system:notify")
