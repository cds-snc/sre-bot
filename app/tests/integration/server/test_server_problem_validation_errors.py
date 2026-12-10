"""A request that fails validation answers 422 problem details naming each failure, never the caller's input.

The real application is built by the factory, and probe routes with a typed body, a
``dict | str`` body (the legacy webhook route's signature), a query and a header
parameter are added to it. Requests go through Starlette's TestClient, so the real
request_id middleware, body cap and exception handlers answer. Assertions read the
media type, the problem members and each ``errors`` entry; the secret-looking value is
a marker string that must not appear anywhere in the answer.
"""

import json
from collections.abc import Iterator
from typing import Annotated, Literal

import pytest
from fastapi import Body, FastAPI, Header, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, field_validator

from contracts.http import PROBLEM_MEDIA_TYPE
from server import server
from server.configuration import get_server_settings

pytestmark = pytest.mark.integration

SECRET = "xoxb-marker-never-echoed"
CAP = 3


class Item(BaseModel):
    """A probe body with typed fields, a nested list, a map and a validator that names the value it refuses."""

    name: str
    count: int
    tags: list[int] = []
    scores: dict[str, int] = {}
    code: str = "ok"

    @field_validator("code")
    @classmethod
    def _known_code(cls, value: str) -> str:
        if value != "ok":
            raise ValueError(f"unknown code {value}")
        return value


class Cat(BaseModel):
    """One member of a tagged union."""

    kind: Literal["cat"]


class Dog(BaseModel):
    """The other member of a tagged union."""

    kind: Literal["dog"]


class Pet(BaseModel):
    """A probe body whose member is chosen by its kind tag."""

    pet: Cat | Dog = Field(discriminator="kind")


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    """The real application with a small error cap and four probe routes."""
    monkeypatch.setenv("SERVER__MAX_VALIDATION_ERRORS", str(CAP))
    get_server_settings.cache_clear()
    application = server.create_app()

    @application.post("/probe/item")
    async def item(payload: Item) -> None:
        del payload

    @application.post("/probe/pet")
    async def pet(payload: Pet) -> None:
        del payload

    @application.post("/probe/hook/{webhook_id}")
    async def hook(webhook_id: str, payload: dict | str = Body(...)) -> None:
        del webhook_id, payload

    @application.get("/probe/query")
    async def query(limit: Annotated[int, Query()]) -> None:
        del limit

    @application.get("/probe/header")
    async def header(x_probe: Annotated[int, Header()]) -> None:
        del x_probe

    yield application
    get_server_settings.cache_clear()


def test_a_wrong_type_answers_422_problem_details_with_a_pointer_per_failure(app: FastAPI) -> None:
    response = TestClient(app).post("/probe/item", json={"name": "ok", "count": "many", "tags": [1, "x"]})

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.headers["content-language"] == "en"
    body = response.json()
    assert body["type"] == "urn:problem:unprocessable-content"
    assert body["title"] == "Unprocessable Content"
    assert body["status"] == 422
    assert {entry["pointer"] for entry in body["errors"]} == {"#/count", "#/tags/1"}
    for entry in body["errors"]:
        assert set(entry) == {"detail", "pointer", "type"}
        assert entry["type"] == "int_parsing"


def test_a_missing_body_field_is_pointed_at_and_a_missing_body_points_at_the_root(app: FastAPI) -> None:
    client = TestClient(app)

    missing_field = client.post("/probe/item", json={"name": "ok"}).json()["errors"]
    missing_body = client.post("/probe/item").json()["errors"]

    assert missing_field == [{"detail": "Field required", "pointer": "#/count", "type": "missing"}]
    assert missing_body == [{"detail": "Field required", "pointer": "#", "type": "missing"}]


def test_a_message_that_may_carry_the_value_is_replaced_by_a_fixed_detail(app: FastAPI) -> None:
    """A validator's own message may name the value it refused, so only its type is kept."""
    errors = TestClient(app).post("/probe/item", json={"name": "ok", "count": 1, "code": "zz"}).json()["errors"]

    assert errors == [{"detail": "The value is not valid.", "pointer": "#/code", "type": "value_error"}]


def test_a_pointer_segment_is_escaped_and_percent_encoded_as_a_uri_fragment(app: FastAPI) -> None:
    errors = TestClient(app).post("/probe/item", json={"name": "ok", "count": 1, "scores": {"a b/c~%#": "x"}}).json()["errors"]

    assert [entry["pointer"] for entry in errors] == ["#/scores/a%20b~1c~0%25%23"]


def test_a_body_that_is_not_json_points_at_the_root(app: FastAPI) -> None:
    response = TestClient(app).post("/probe/item", content=b'{"name": ', headers={"content-type": "application/json"})

    assert response.status_code == 422
    assert response.json()["errors"] == [{"detail": "JSON decode error", "pointer": "#", "type": "json_invalid"}]


def test_query_and_header_failures_name_their_location_and_parameter(app: FastAPI) -> None:
    client = TestClient(app)

    query = client.get("/probe/query", params={"limit": SECRET}).json()["errors"]
    header = client.get("/probe/header", headers={"x-probe": SECRET}).json()["errors"]

    assert query == [{"detail": query[0]["detail"], "location": "query", "parameter": "limit", "type": "int_parsing"}]
    assert header == [{"detail": header[0]["detail"], "location": "header", "parameter": "x-probe", "type": "int_parsing"}]


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/probe/item", {"name": "ok", "count": SECRET}),
        ("/probe/item", {"name": {"token": SECRET}, "count": 1}),
        ("/probe/hook/abc", [SECRET]),
        ("/probe/item", {"name": "ok", "count": 1, "code": SECRET}),
        ("/probe/pet", {"pet": {"kind": SECRET}}),
    ],
)
def test_the_callers_input_never_appears_in_the_answer(app: FastAPI, path: str, payload: object) -> None:
    response = TestClient(app).post(path, json=payload)

    assert response.status_code == 422
    assert SECRET not in response.text
    assert all("input" not in entry and "ctx" not in entry for entry in response.json()["errors"])


def test_a_body_nested_far_beyond_the_recursion_limit_answers_422_not_500(app: FastAPI) -> None:
    """The legacy webhook signature receives a list nested 5,000 deep, well under the body cap."""
    depth = 5_000
    nested = "[" * depth + "]" * depth

    response = TestClient(app, raise_server_exceptions=True).post(
        "/probe/hook/abc", content=nested, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert len(response.content) < 2_048


def test_a_pointer_keeps_its_first_ten_segments(app: FastAPI) -> None:
    deep: object = "x"
    for _ in range(15):
        deep = [deep]
    payload = {"name": "ok", "count": 1, "tags": deep}

    errors = TestClient(app).post("/probe/item", content=json.dumps(payload)).json()["errors"]

    assert all(entry["pointer"].count("/") <= 10 for entry in errors)


def test_more_failures_than_the_cap_answer_only_the_first_ones(app: FastAPI) -> None:
    payload = {"name": 1, "count": "x", "tags": ["a", "b", "c", "d"]}

    errors = TestClient(app).post("/probe/item", json=payload).json()["errors"]

    assert len(errors) == CAP


def test_the_body_request_id_equals_the_echoed_header(app: FastAPI) -> None:
    response = TestClient(app).post("/probe/item", json={}, headers={"X-Request-ID": "probe-request-0001"})

    assert response.headers["x-request-id"] == "probe-request-0001"
    assert response.json()["request_id"] == "probe-request-0001"


def test_openapi_documents_each_422_as_problem_details_with_the_errors_member(app: FastAPI) -> None:
    document = app.openapi()

    unprocessable = document["paths"]["/probe/item"]["post"]["responses"]["422"]
    schema = unprocessable["content"][PROBLEM_MEDIA_TYPE]["schema"]
    assert set(unprocessable["content"]) == {PROBLEM_MEDIA_TYPE}
    assert set(schema["required"]) == {"type", "title", "status", "errors"}
    body_entry, parameter_entry = schema["properties"]["errors"]["items"]["oneOf"]
    assert set(body_entry["required"]) == {"detail", "type", "pointer"}
    assert set(parameter_entry["required"]) == {"detail", "type", "location", "parameter"}
    fields = [*schema["properties"].values(), *body_entry["properties"].values(), *parameter_entry["properties"].values()]
    assert all(field.get("description") for field in fields)
    assert "HTTPValidationError" not in document.get("components", {}).get("schemas", {})
