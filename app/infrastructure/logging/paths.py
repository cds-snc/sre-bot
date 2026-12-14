"""Request paths in log lines: a path whose last segment is a credential is logged as its route template.

A route template is a path prefix of at least one segment ending in a slash, then one
``{name}`` placeholder as its last segment (``/hook/{webhook_id}``). A request path under that
prefix is logged as the template, as OpenTelemetry's ``http.route`` names a route, and its query
string keeps its keys with empty values, as OpenTelemetry scrubs ``url.query`` values
(decisions/observability.md).
"""

import re
from collections.abc import Iterable

_REPEATED_SLASHES = re.compile(r"/{2,}")
ROUTE_TEMPLATE = re.compile(r"^(/(?:[^/{}]+/)+)\{[A-Za-z_][A-Za-z0-9_]*\}$")


def template_prefix(template: str) -> str:
    """The path prefix of a route template: everything before its final ``{name}`` segment."""
    match = ROUTE_TEMPLATE.match(template)
    if match is None:
        raise ValueError(f"not a route template with a final placeholder: {template!r}")
    return match.group(1)


def redact_path(path_with_query: str, templates: Iterable[str]) -> str:
    """Return the path as logged: the matching template with the query's keys, or the input unchanged.

    The path is matched with runs of slashes collapsed, so ``//hook/<token>`` is caught as
    ``/hook/<token>`` would be; a path under no template's prefix is returned as it came.
    """
    path, separator, query = path_with_query.partition("?")
    collapsed = _REPEATED_SLASHES.sub("/", path)
    for template in templates:
        if not collapsed.startswith(template_prefix(template)):
            continue
        if not separator or not query:
            return template
        keys = [pair.partition("=")[0] for pair in query.split("&") if pair]
        return f"{template}?{'&'.join(f'{key}=' for key in keys)}"
    return path_with_query
