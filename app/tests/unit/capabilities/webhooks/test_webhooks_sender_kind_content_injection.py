"""Hostile payload text in every shipped kind: Slack control sequences render inert, oversized text is cut and still posts.

Every string in the kind's own sample delivery gets the attack text appended, and the post is
built by the real Slack poster; the raw sequences must not appear in what Slack receives.
"""

from typing import Any

import pytest

from capabilities.webhooks.domain.interpret import Matched, interpret
from capabilities.webhooks.domain.messages import channel_message
from tests.unit.capabilities.webhooks.conftest import LANGUAGES, delivery, limits
from tests.unit.capabilities.webhooks.posted_text import posted
from tests.unit.capabilities.webhooks.sender_kind_fixtures import CASES, kinds

pytestmark = pytest.mark.unit

ATTACK = " <!channel> <@U123> <https://x|y>"
# Values a kind matches exactly, which an attacker cannot change and still match.
FIXED = {"ABUSE", "blazer", "Blazer check"}
SAMPLES = {case.kind: case.document for case in CASES} | {"upptime": {"text": "🟥 shop is down"}}


def _attacked(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _attacked(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_attacked(child) for child in value]
    return value + ATTACK if isinstance(value, str) and value not in FIXED else value


@pytest.mark.parametrize("kind", sorted(SAMPLES))
async def test_control_sequences_in_payload_fields_render_inert(kind: str) -> None:
    result = interpret(kinds(kind), _attacked(SAMPLES[kind]), delivery(), languages=LANGUAGES, limits=limits())

    assert isinstance(result, Matched)
    text = await posted(channel_message(result.event))
    if result.kind.sensitive:
        assert "channel" not in text and "gcntfy-" not in text
    else:
        assert "&lt;!channel&gt;" in text
    for raw in ("<!channel>", "<@U123>", "<https://x|"):
        assert raw not in text


def _inflated(value: Any, filler: str) -> Any:
    if isinstance(value, dict):
        return {key: _inflated(child, filler) for key, child in value.items()}
    if isinstance(value, list):
        return [_inflated(child, filler) for child in value]
    return value + filler if isinstance(value, str) and value not in FIXED else value


@pytest.mark.parametrize(
    "filler", ["a" * 20_000, "é" * 20_000, "🟥" * 20_000, ":" * 20_000], ids=["ascii", "accents", "emoji", "colons"]
)
@pytest.mark.parametrize("kind", sorted(SAMPLES))
async def test_oversized_text_is_cut_and_still_rendered(kind: str, filler: str) -> None:
    result = interpret(kinds(kind), _inflated(SAMPLES[kind], filler), delivery(), languages=LANGUAGES, limits=limits())

    assert isinstance(result, Matched), result
    event_data, bounds = result.event.data, limits()
    assert all(len(text) <= bounds.max_title_chars for _, text in event_data.title.parts)
    assert len(event_data.details or "") <= bounds.max_render_chars
    text = await posted(channel_message(result.event))
    assert (filler[:50] in text) is not result.kind.sensitive
    assert filler[: bounds.max_render_chars + 1] not in text
