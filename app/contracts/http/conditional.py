"""Conditional requests: an If-Match header read as RFC 9110 13.1.1 evaluates it, and one entity tag written.

If-Match compares strongly, so a weak tag never matches and is dropped. ``*`` matches any current
representation. A list matches through any of its tags; a comma inside quotes belongs to its tag
(RFC 9110 8.8.3). A header that cannot be read, a character outside etagc included, keeps the strong tags read before the first element
that could not be, possibly none: it is a condition that is false (412), never a request without
one. An entity tag's value is opaque: only the resource that issued it reads meaning into it
(decisions/errors-and-http.md, Conditional requests).
"""

import re
from dataclasses import dataclass, field
from typing import Self

# etagc (RFC 9110 8.8.3): "!", "#" to "~", and obs-text (0x80 to 0xFF, as a Latin-1 decoded header carries it).
_TAG = re.compile(r"[\x21\x23-\x7e\x80-\xff]*")
# etagc in ASCII: obs-text is never written.
_ETAGC = re.compile(r"[\x21\x23-\x7e]*")
_OWS = " \t"


def _skip_ows(header: str, position: int) -> int:
    while position < len(header) and header[position] in _OWS:
        position += 1
    return position


def _element(header: str, position: int) -> tuple[str | None, int] | None:
    """The tag of the list element at ``position`` (None when weak) and where the next one starts, or None.

    An element is an optional ``W/``, a quoted tag of etagc, optional whitespace, then a comma or the
    end. It is read by hand and its tag checked by one character class, so no pattern backtracks over
    the header.
    """
    weak = header.startswith("W/", position)
    start = position + 2 if weak else position
    if start >= len(header) or header[start] != '"':
        return None
    end = header.find('"', start + 1)
    if end < 0 or _TAG.fullmatch(header, start + 1, end) is None:
        return None
    after = _skip_ows(header, end + 1)
    if after < len(header) and header[after] != ",":
        return None
    return (None if weak else header[start + 1 : end]), after + 1


@dataclass(frozen=True)
class IfMatch:
    """An If-Match condition: the strong tags it names, or any current representation."""

    tags: frozenset[str] = field(default=frozenset())
    any: bool = False

    @classmethod
    def parse(cls, header: str | None) -> Self | None:
        """The condition ``header`` states, or None when the request sent none."""
        if header is None:
            return None
        if header.strip() == "*":
            return cls(any=True)
        tags: set[str] = set()
        position = _skip_ows(header, 0)
        while position < len(header):
            if header[position] == ",":
                position = _skip_ows(header, position + 1)
                continue
            element = _element(header, position)
            if element is None:
                break
            tag, position = element
            if tag is not None:
                tags.add(tag)
            position = _skip_ows(header, position)
        return cls(tags=frozenset(tags))

    def matches(self, tag: str) -> bool:
        """Whether the current representation's strong tag value ``tag`` satisfies the condition."""
        return self.any or tag in self.tags


def strong_etag(value: str) -> str:
    """The strong entity tag of the opaque ``value``, quoted for an ETag header.

    Raises:
        ValueError: ``value`` holds a character an entity tag cannot carry.
    """
    if _ETAGC.fullmatch(value) is None:
        raise ValueError(f"{value!r} cannot be an entity tag: only visible ASCII other than a double quote")
    return f'"{value}"'
