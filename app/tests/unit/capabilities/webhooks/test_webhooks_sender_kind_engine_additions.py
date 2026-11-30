"""The split filter, content-authored link URLs and json_path: what they do and where they stop.

Files are validated and compiled as the loader does, then interpreted; each addition has a
boundary case, a refusal and an adversarial body.
"""

import json
import time
from typing import Any

import pytest
from pydantic import ValidationError

from capabilities.webhooks.domain.interpret import Matched, RenderFailed, interpret
from capabilities.webhooks.schemas import SenderKindFile
from tests.unit.capabilities.webhooks.conftest import build_kind, delivery, kind_document, limits, payload

pytestmark = pytest.mark.unit

LABEL = {"en-US": "Open", "fr-FR": "Ouvrir"}


def _interpret(document: dict[str, Any], body: dict[str, Any]) -> Any:
    return interpret([build_kind(document)], body, delivery(), languages=("en-US",), limits=limits())


def _body(**detail: Any) -> dict[str, Any]:
    body = payload()
    body["detail"].update(detail)
    return body


def _summary(template: str, body: dict[str, Any]) -> str:
    document = kind_document()
    document["templates"]["summary"]["en-US"] = template
    result = _interpret(document, body)
    assert isinstance(result, Matched)
    return result.event.data.summary.parts[0][1]


def test_split_takes_a_part_of_an_arn() -> None:
    arn = "arn:aws:sns:ca-central-1:123456789012:t"

    assert _summary('{{ fields.budget | split: ":" | slice: 4, 1 | first }}', _body(name=arn)) == "123456789012"


@pytest.mark.parametrize(
    ("template", "text"),
    [
        ('{{ fields.message | split: ":" | size }}', "0"),
        ('{{ fields.message | split: ":" | slice: 4, 1 | first | default: "unknown" }}', "unknown"),
    ],
)
def test_split_of_an_absent_field_is_empty(template: str, text: str) -> None:
    body = payload()
    del body["detail"]["message"]

    assert _summary(template, body) == text


def test_split_keeps_text_as_text() -> None:
    assert _summary('{{ fields.budget | split: " " | first | append: "<b>" }}', _body(name="a&b c")) == "a&b<b>"


@pytest.mark.parametrize("flood", [" " * 600_000, " \t" * 300_000, ":" * 600_000])
def test_split_is_linear_on_a_body_sized_flood(flood: str) -> None:
    document = kind_document(links=None, alert=None)
    for name in ("title", "summary"):
        document["templates"][name] = dict.fromkeys(("en-US", "fr-FR"), '{{ fields.message | split: " " | size }}')
    document["templates"]["details"] = "x"
    started = time.perf_counter()

    assert isinstance(_interpret(document, _body(message="x" + flood)), Matched)

    assert time.perf_counter() - started < 0.5


def _linked(url: str, **extra: Any) -> dict[str, Any]:
    return kind_document(links=[{"url": url, "allowed_hosts": ["console.example.com"], "label": LABEL, **extra}])


def test_a_content_link_is_built_from_fields() -> None:
    result = _interpret(_linked("https://console.example.com/b?name={{ fields.budget }}"), payload())

    assert isinstance(result, Matched)
    assert [link.url for link in result.event.data.links] == ["https://console.example.com/b?name=sandbox"]


@pytest.mark.parametrize("name", ["evil.example.net/", "console.example.com@evil.example.net/", "console.example.com:x/"])
def test_a_payload_never_moves_a_content_link_to_another_host(name: str) -> None:
    result = _interpret(_linked("https://{{ fields.budget }}"), _body(name=name))

    assert isinstance(result, Matched)
    assert result.event.data.links == ()


def test_link_delimiters_in_a_content_link_are_encoded() -> None:
    result = _interpret(_linked("https://console.example.com/{{ fields.budget }}"), _body(name="a|<b>"))

    assert isinstance(result, Matched)
    assert not set("|<>") & set(result.event.data.links[0].url)


@pytest.mark.parametrize(
    ("link", "message"),
    [
        ({"url": "https://console.example.com/", "label": LABEL}, "allowed_hosts"),
        (
            {"url": "https://console.example.com/", "field": "console", "allowed_hosts": ["console.example.com"], "label": LABEL},
            "exactly one",
        ),
        ({"label": LABEL}, "exactly one"),
        ({"field": "console", "allowed_hosts": ["console.example.com"], "label": LABEL}, "allowed_hosts"),
        (
            {"url": "https://console.example.com/{{ fields.nope }}", "allowed_hosts": ["console.example.com"], "label": LABEL},
            "fields.nope",
        ),
    ],
)
def test_a_link_that_is_not_one_form_is_refused(link: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        SenderKindFile.model_validate(kind_document(links=[link]))


def _nested(**spec: Any) -> dict[str, Any]:
    document = kind_document()
    document["fields"]["message"] = {"path": "$.detail.raw", "json_path": "$.a.b", **spec}
    return document


def test_json_path_reads_inside_a_json_string() -> None:
    result = _interpret(_nested(), _body(raw=json.dumps({"a": {"b": "inner"}})))

    assert isinstance(result, Matched)
    assert result.event.data.details == "inner"


@pytest.mark.parametrize("raw", ["not json", "{", '{"a": 1, "a": 2}', "[1]", "7", None, {"a": {"b": "x"}}, "[" * 100 + "]" * 100])
def test_json_path_over_anything_else_is_an_absent_field(raw: Any) -> None:
    result = _interpret(_nested(), _body(raw=raw))

    assert isinstance(result, Matched)
    assert result.event.data.details is None


def test_a_required_json_path_field_that_is_absent_fails_rendering() -> None:
    assert isinstance(_interpret(_nested(required=True), _body(raw="not json")), RenderFailed)


def test_json_path_must_be_a_singular_query() -> None:
    with pytest.raises(ValidationError, match="singular"):
        SenderKindFile.model_validate(_nested(json_path="$..b"))


def test_many_json_path_fields_over_one_body_sized_string_stay_fast() -> None:
    document = kind_document()
    for index in range(20):
        document["fields"][f"f{index}"] = {"path": "$.detail.raw", "json_path": "$.a.b"}
    raw = json.dumps({"pad": list(range(80_000)), "a": {"b": "inner"}})
    started = time.perf_counter()

    result = _interpret(document, _body(raw=raw))

    assert isinstance(result, Matched)
    assert time.perf_counter() - started < 0.5
