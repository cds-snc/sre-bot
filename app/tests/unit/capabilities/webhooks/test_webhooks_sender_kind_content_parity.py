"""The shipped sender kinds: they load, match their legacy deliveries and carry the same facts.

Each case goes through the protocol's decoded document, the kinds in the legacy priority order,
and the Slack poster's layout over a recording client, so the facts are asserted on what is
posted. Only the en-US part is compared: the legacy messages are English.
"""

import json
from pathlib import Path

import pytest

from capabilities.webhooks.domain.interpret import Matched, Suppressed, interpret
from capabilities.webhooks.domain.kinds import first_match
from capabilities.webhooks.domain.messages import channel_message
from capabilities.webhooks.schemas import sender_kinds_content_kind
from tests.unit.capabilities.webhooks.conftest import LANGUAGES, delivery, limits
from tests.unit.capabilities.webhooks.posted_text import posted
from tests.unit.capabilities.webhooks.sender_kind_fixtures import (
    ALL_KINDS,
    CASES,
    ROOTS,
    SNS_ORDER,
    SUPPRESSED,
    UPPTIME,
    Case,
    kinds,
    load,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("root", ROOTS, ids=["content", "examples"])
def test_every_kind_is_provided_and_valid(root: Path) -> None:
    assert set(load(root).items(sender_kinds_content_kind())) == set(ALL_KINDS)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.kind)
async def test_a_delivery_is_matched_by_its_kind_and_posted_with_its_facts(case: Case) -> None:
    result = interpret(kinds(*SNS_ORDER), case.document, delivery(), languages=("en-US",), limits=limits())

    assert isinstance(result, Matched)
    assert result.kind.id == case.kind
    text = await posted(channel_message(result.event))
    for fact in case.facts:
        assert json.dumps(fact, ensure_ascii=False)[1:-1] in text


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.kind)
def test_every_kind_words_both_languages(case: Case) -> None:
    result = interpret(kinds(*SNS_ORDER), case.document, delivery(), languages=LANGUAGES, limits=limits())

    assert isinstance(result, Matched)
    assert [language for language, _ in result.event.data.title.parts] == list(LANGUAGES)
    assert all(text for _, text in result.event.data.title.parts)


@pytest.mark.parametrize(("text", "header"), UPPTIME)
def test_an_upptime_message_keeps_its_header_and_its_text(text: str, header: str) -> None:
    result = interpret(kinds("upptime"), {"text": text}, delivery(), languages=("en-US",), limits=limits())

    assert isinstance(result, Matched)
    assert header in result.event.data.title.plain_text()
    assert result.event.data.details == text


def test_a_budget_auto_adjustment_is_suppressed() -> None:
    result = interpret(kinds(*SNS_ORDER), SUPPRESSED, delivery(), languages=LANGUAGES, limits=limits())

    assert result == Suppressed("budget-auto-adjustment")


def test_the_declared_order_decides_between_kinds_that_both_match() -> None:
    """A Blazer subject over a budget text matches two kinds; the instance's order picks one, in both directions."""
    document = {"Subject": "Blazer check", "Message": "AWS Budget Notification"}
    forward, backward = kinds("blazer-check", "budget-notification"), kinds("budget-notification", "blazer-check")

    first, second = first_match(forward, document), first_match(backward, document)

    assert first is not None and second is not None
    assert (first.id, second.id) == ("blazer-check", "budget-notification")


async def test_the_console_link_points_at_the_console_for_the_alarm() -> None:
    case = next(case for case in CASES if case.kind == "cloudwatch-alarm")
    result = interpret(kinds("cloudwatch-alarm"), case.document, delivery(), languages=("en-US",), limits=limits())

    assert isinstance(result, Matched)
    (link,) = result.event.data.links
    assert link.url == (
        "https://console.aws.amazon.com/cloudwatch/home?region=ca-central-1#alarm:alarmFilter=ANY;name=checkout-5xx-rate"
    )
