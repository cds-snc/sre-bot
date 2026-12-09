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

# One list element: an optional weak prefix and a quoted tag of etagc (RFC 9110 8.8.3: "!", "#" to "~"
# and obs-text, 0x80 to 0xFF as a Latin-1 decoded header carries it), then a separator or the end.
_ELEMENT = re.compile(r'[ \t]*(W/)?"([\x21\x23-\x7e\x80-\xff]*)"[ \t]*(?:,|$)')
_EMPTY_ELEMENT = re.compile(r"[ \t]*,")
# etagc (RFC 9110 8.8.3) in ASCII: "!" and "#" to "~"; obs-text is never written.
_ETAGC = re.compile(r"[\x21\x23-\x7e]*")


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
        position = 0
        while position < len(header):
            if header[position:].strip() == "":
                break
            if empty := _EMPTY_ELEMENT.match(header, position):
                position = empty.end()
                continue
            element = _ELEMENT.match(header, position)
            if element is None:
                break
            if element.group(1) is None:
                tags.add(element.group(2))
            position = element.end()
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
