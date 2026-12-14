"""Unit tests for redact_path, which logs a credential-bearing request path as its route template.

The route templates are passed as arguments, never read from a deployment file. A template's
prefix is everything before its final ``{name}`` segment; a path under that prefix is logged as
the template; a query string keeps its keys and loses its values, as OpenTelemetry's
``url.query`` guidance scrubs values; any other path is unchanged.
"""

import pytest

from infrastructure.logging.paths import redact_path

pytestmark = pytest.mark.unit

TEMPLATES = ("/hook/{webhook_id}", "/api/v1/hook/{webhook_id}")
TOKEN = "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (f"/hook/{TOKEN}", "/hook/{webhook_id}"),
        (f"/api/v1/hook/{TOKEN}", "/api/v1/hook/{webhook_id}"),
        (f"/hook/{TOKEN}/extra", "/hook/{webhook_id}"),
        (f"//hook/{TOKEN}", "/hook/{webhook_id}"),
        (f"/api//v1/hook/{TOKEN}", "/api/v1/hook/{webhook_id}"),
        ("/hook/5e6f%2D7a8b", "/hook/{webhook_id}"),
        ("/hook/", "/hook/{webhook_id}"),
    ],
)
def test_redact_path_logs_a_path_under_a_prefix_as_its_template(path: str, expected: str) -> None:
    """Whatever follows a template's prefix, repeated slashes or percent-encoding included, is its placeholder."""
    assert redact_path(path, TEMPLATES) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (f"/hook/{TOKEN}?source=alarm&x=1", "/hook/{webhook_id}?source=&x="),
        (f"/hook/{TOKEN}?flag", "/hook/{webhook_id}?flag="),
        (f"/hook/{TOKEN}?", "/hook/{webhook_id}"),
    ],
)
def test_redact_path_keeps_query_keys_and_drops_values(path: str, expected: str) -> None:
    """A query string on a redacted path keeps each key, in order, with an empty value."""
    assert redact_path(path, TEMPLATES) == expected


@pytest.mark.parametrize(
    "path",
    ["/health", "/geolocate/203.0.113.7", "/api/v1/webhooks?page=2", "/hooks/abc", "/api/v1/hookx/abc", "/"],
)
def test_redact_path_leaves_other_paths_unchanged(path: str) -> None:
    """A path under no template's prefix, its query string included, is returned as it came."""
    assert redact_path(path, TEMPLATES) == path


def test_redact_path_with_no_templates_changes_nothing() -> None:
    """An empty template list redacts nothing."""
    assert redact_path(f"/hook/{TOKEN}?a=b", ()) == f"/hook/{TOKEN}?a=b"


def test_redact_path_uses_each_templates_own_placeholder() -> None:
    """The placeholder logged is the one the matching template names."""
    assert redact_path("/private/tok?k=v", ("/private/{key}",)) == "/private/{key}?k="
