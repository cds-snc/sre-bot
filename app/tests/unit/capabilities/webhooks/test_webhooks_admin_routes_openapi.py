"""The OpenAPI document of the /api/v1/webhooks routes.

The document is generated from an app that mounts the plugin's routes. Assertions cover the one
webhook-admin tag, a summary and a description on every operation, the bearer scheme, the problem
statuses each operation documents (FastAPI's 422 aside), the If-Match and ETag headers, and a description on every
property of every schema the routes use.
"""

from typing import Any

import pytest

from tests.unit.capabilities.webhooks.admin_fakes import admin
from tests.unit.capabilities.webhooks.admin_route_fakes import PREFIX, admin_app

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("route_configuration")]

# Every operation takes a path or query parameter, so FastAPI documents its own 422 on each.
COMMON = {"401", "403", "502", "503"}
EXPECTED_ERRORS = {
    ("get", PREFIX): {"400"},
    ("get", f"{PREFIX}/{{instance_ref}}"): {"404"},
    ("patch", f"{PREFIX}/{{instance_ref}}"): {"400", "404", "409", "412", "428"},
    ("get", f"{PREFIX}/{{instance_ref}}/observations"): {"404"},
    ("post", f"{PREFIX}/{{instance_ref}}/disable"): {"404", "409", "412"},
    ("post", f"{PREFIX}/{{instance_ref}}/enable"): {"404", "409", "412"},
    ("get", f"{PREFIX}/{{instance_ref}}/deliveries"): {"400", "404"},
    ("post", f"{PREFIX}/{{instance_ref}}/deliveries/{{delivery_id}}/replay"): {"404", "409"},
}


@pytest.fixture
def document() -> dict[str, Any]:
    app, _ = admin_app(admin())
    return app.openapi()


def _operations(document: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (method, path): operation
        for path, item in document["paths"].items()
        if path.startswith(PREFIX)
        for method, operation in item.items()
    }


def test_the_routes_are_exactly_the_admin_operations(document: dict[str, Any]) -> None:
    assert set(_operations(document)) == set(EXPECTED_ERRORS)


def test_every_operation_has_one_tag_a_summary_a_description_and_the_bearer_scheme(document: dict[str, Any]) -> None:
    for key, operation in _operations(document).items():
        assert operation["tags"] == ["webhook-admin"], key
        assert operation["summary"].strip(), key
        assert operation["description"].strip(), key
        assert operation["security"] == [{"HTTPBearer": []}], key


def test_every_operation_documents_its_problem_statuses(document: dict[str, Any]) -> None:
    for key, operation in _operations(document).items():
        errors = {status for status in operation["responses"] if not status.startswith("2")}
        assert errors == COMMON | EXPECTED_ERRORS[key] | {"422"}, key
        for status in errors - {"422"}:
            assert "application/problem+json" in operation["responses"][status]["content"], (key, status)


def test_conditional_operations_document_if_match_and_single_instances_the_etag(document: dict[str, Any]) -> None:
    operations = _operations(document)
    for key in [k for k in operations if k[0] in {"patch", "post"} and "replay" not in k[1]]:
        names = {parameter["name"] for parameter in operations[key]["parameters"] if parameter["in"] == "header"}
        assert names == {"If-Match"}, key
    for key in [("get", f"{PREFIX}/{{instance_ref}}"), ("patch", f"{PREFIX}/{{instance_ref}}")]:
        assert "ETag" in operations[key]["responses"]["200"]["headers"], key


def _properties(schema: dict[str, Any]) -> dict[str, Any]:
    return schema.get("properties", {})


def test_every_schema_property_is_described(document: dict[str, Any]) -> None:
    schemas = document["components"]["schemas"]
    used = {
        name
        for name in schemas
        if name.startswith(("Webhook", "Instance", "Delivery", "Owner", "Conversation", "Destination", "Observations", "Write"))
    }
    assert used >= {"WebhookInstance", "InstanceUpdateRequest", "DeliveryListResponse"}
    for name in used:
        for field, schema in _properties(schemas[name]).items():
            assert schema.get("description", "").strip(), f"{name}.{field}"
