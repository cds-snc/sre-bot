"""Unit tests for the WebhookAdmin listing: in-memory pages over the instances table, with an opaque token.

Instances are seeded into ``InMemoryRecordStore`` in stored shapes, some malformed. Assertions check the
pages' order and tokens, how malformed records read, and that no result holds a URL token.
"""

import pytest

from capabilities.webhooks.domain.kinds import AuthTier, InstanceState
from contracts.operations import OperationStatus
from contracts.operations.codes import ErrorCode
from contracts.records import READ_LIMIT_EXCEEDED
from tests.unit.capabilities.webhooks.admin_fakes import admin, stored_instance

pytestmark = pytest.mark.unit


async def test_pages_follow_instance_ref_order_and_end_without_a_token() -> None:
    made = admin(*(stored_instance(f"ref-{n}") for n in (4, 2, 5, 1, 3)))

    first = await made.service.list_instances(page_size=2)
    assert first.data is not None and first.data.next_page_token is not None
    second = await made.service.list_instances(page_size=2, page_token=first.data.next_page_token)
    assert second.data is not None and second.data.next_page_token is not None
    third = await made.service.list_instances(page_size=2, page_token=second.data.next_page_token)

    assert third.data is not None
    pages = [[record.instance_ref for record in page.data.records] for page in (first, second, third) if page.data]
    assert pages == [["ref-1", "ref-2"], ["ref-3", "ref-4"], ["ref-5"]]
    assert third.data.next_page_token is None


async def test_the_page_token_is_opaque() -> None:
    made = admin(stored_instance("ref-1"), stored_instance("ref-2"))

    page = await made.service.list_instances(page_size=1)

    assert page.data is not None and page.data.next_page_token is not None
    assert "ref-1" not in page.data.next_page_token


@pytest.mark.parametrize(
    ("page_size", "page_token"),
    [(0, None), (201, None), (None, "not-a-token"), (None, "eyJ2IjogOX0")],
    ids=["below-one", "over-the-maximum", "undecodable-token", "unknown-token-version"],
)
async def test_a_page_size_or_token_out_of_bounds_is_an_invalid_request(page_size: int | None, page_token: str | None) -> None:
    made = admin(stored_instance())

    result = await made.service.list_instances(page_size=page_size, page_token=page_token)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_REQUEST)


async def test_the_default_page_size_applies_without_one() -> None:
    made = admin(*(stored_instance(f"ref-{n:03}") for n in range(60)))

    page = await made.service.list_instances()

    assert page.data is not None and len(page.data.records) == 50


async def test_no_record_holds_the_url_token_or_the_write_id() -> None:
    made = admin(stored_instance(url_id="secret-url-token", last_write_id="write-x"))

    page = await made.service.list_instances()
    got = await made.service.get("ref-1")

    assert "secret-url-token" not in repr(page) + repr(got)
    assert "write-x" not in repr(page) + repr(got)


async def test_malformed_optional_attributes_are_dropped_and_the_record_stays_readable() -> None:
    made = admin(
        stored_instance(name=5, owner="sre", sender_kinds="budget-alert", topic_arns=[1], destinations=[{"system": "x"}])
    )

    page = await made.service.list_instances()

    assert page.data is not None
    [record] = page.data.records
    assert (record.name, record.owner, record.sender_kinds, record.topic_arns, record.destinations) == (None, None, (), (), ())
    assert (record.unreadable, record.auth_tier, record.state) == (frozenset(), AuthTier.LEGACY, InstanceState.ACTIVE)


async def test_an_item_without_an_instance_ref_is_not_listed() -> None:
    made = admin(stored_instance("ref-1"), stored_instance("ref-2", instance_ref=None, url_id="legacy-only"))

    page = await made.service.list_instances()

    assert page.data is not None and [record.instance_ref for record in page.data.records] == ["ref-1"]


async def test_a_table_over_the_instance_limit_is_refused_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOKS__MAX_INSTANCES", "2")
    from capabilities.webhooks.settings import get_webhooks_settings  # noqa: PLC0415 - read after the override

    get_webhooks_settings.cache_clear()
    made = admin(*(stored_instance(f"ref-{n}") for n in range(3)))

    result = await made.service.list_instances()

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, READ_LIMIT_EXCEEDED)
