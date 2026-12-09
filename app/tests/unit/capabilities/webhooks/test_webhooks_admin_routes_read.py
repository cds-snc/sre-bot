"""The /api/v1/webhooks read routes: the listing, one instance, its observations and its deliveries.

The routes run over the real WebhookAdminService on seeded in-memory tables, under a static
Authorizer that grants webhooks.admin. Assertions cover the response bodies, the strong ETag header
and its etag field on a single instance, paging through the opaque token, the 400 and 404 problems
with their details, and that no body ever carries an instance's URL token.
"""

import pytest

from capabilities.webhooks.domain.inbox import ItemState
from tests.unit.capabilities.webhooks.admin_fakes import TENANT, admin, stored_instance, stored_item
from tests.unit.capabilities.webhooks.admin_route_fakes import PREFIX, routes

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("route_configuration")]


def test_one_instance_answers_its_record_with_a_strong_etag_and_the_same_etag_field() -> None:
    with routes(admin(stored_instance("ref-1"))) as api:
        response = api.client.get(f"{PREFIX}/ref-1", headers=api.auth)

    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert response.json() == {
        "instance_ref": "ref-1",
        "revision": 3,
        "etag": '"3"',
        "name": "budgets",
        "owner": {"team": "sre", "contact": {"system": "slack", "tenant": TENANT, "conversation_id": "C-TEAM"}},
        "auth_tier": "legacy",
        "protocol": "aws_sns",
        "sender_kinds": ["budget-alert"],
        "destinations": [{"system": "slack", "tenant": TENANT, "conversation_id": "C1", "triage": True}],
        "state": "active",
        "topic_arns": [],
        "unreadable": [],
    }


def test_an_unreadable_record_is_listed_with_the_values_named() -> None:
    with routes(admin(stored_instance("ref-1", state="paused", auth_tier="open"))) as api:
        body = api.client.get(f"{PREFIX}/ref-1", headers=api.auth).json()

    assert body["unreadable"] == ["auth_tier", "state"]
    assert (body["state"], body["auth_tier"]) == (None, None)


def test_an_unknown_instance_answers_404_problem() -> None:
    with routes(admin()) as api:
        response = api.client.get(f"{PREFIX}/missing", headers=api.auth)

    assert response.status_code == 404
    assert response.headers["Content-Type"] == "application/problem+json"
    assert "ETag" not in response.headers


def test_the_listing_pages_in_ref_order_through_the_next_page_token() -> None:
    with routes(admin(*(stored_instance(f"ref-{n}") for n in (3, 1, 2)))) as api:
        first = api.client.get(PREFIX, params={"page_size": 2}, headers=api.auth).json()
        second = api.client.get(PREFIX, params={"page_size": 2, "page_token": first["next_page_token"]}, headers=api.auth).json()

    assert [item["instance_ref"] for item in first["webhooks"]] == ["ref-1", "ref-2"]
    assert [item["etag"] for item in first["webhooks"]] == ['"3"', '"3"']
    assert [item["instance_ref"] for item in second["webhooks"]] == ["ref-3"]
    assert second["next_page_token"] is None


@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"page_size": 0}, "page_size is between 1 and 200"),
        ({"page_token": "bm90LWEtdG9rZW4"}, "page_token is not one this listing issued"),
    ],
    ids=["size", "token"],
)
def test_a_listing_out_of_bounds_answers_400_with_the_reason(params: dict[str, object], detail: str) -> None:
    with routes(admin(stored_instance("ref-1"))) as api:
        response = api.client.get(PREFIX, params=params, headers=api.auth)

    assert response.status_code == 400
    assert response.json()["type"] == "urn:problem:invalid-request"
    assert response.json()["detail"] == detail


def test_observations_answer_the_facts_and_topics_seen() -> None:
    observed = stored_instance("ref-1", observed_body_json="2026-12-01T00:00:00Z")
    with routes(admin(observed)) as api:
        response = api.client.get(f"{PREFIX}/ref-1/observations", headers=api.auth)
        missing = api.client.get(f"{PREFIX}/missing/observations", headers=api.auth)

    assert response.status_code == 200
    assert response.json() == {"facts": {"body_json": "2026-12-01T00:00:00Z"}, "topic_arns": []}
    assert missing.status_code == 404


def test_deliveries_answer_the_last_items_without_their_payload() -> None:
    made = admin(stored_instance("ref-1"), inbox=[stored_item("delivery-1", state=ItemState.DEAD)])
    with routes(made) as api:
        response = api.client.get(f"{PREFIX}/ref-1/deliveries", headers=api.auth)

    assert response.status_code == 200
    (delivery,) = response.json()["deliveries"]
    assert delivery == {
        "id": "ZGVsaXZlcnktMQ",
        "received_at": "2026-12-09T11:50:00Z",
        "kind": "event",
        "state": "dead",
        "outcome": "attempts",
        "attempts": 8,
    }
    assert "payload text" not in response.text


def test_deliveries_out_of_bounds_answer_400_and_of_an_unknown_instance_404() -> None:
    with routes(admin(stored_instance("ref-1"))) as api:
        bounds = api.client.get(f"{PREFIX}/ref-1/deliveries", params={"limit": 0}, headers=api.auth)
        missing = api.client.get(f"{PREFIX}/missing/deliveries", headers=api.auth)

    assert (bounds.status_code, missing.status_code) == (400, 404)


def test_no_read_answer_carries_the_url_token() -> None:
    made = admin(stored_instance("ref-1", url_id="url-token-secret"), inbox=[stored_item("delivery-1")])
    with routes(made) as api:
        answers = [
            api.client.get(path, headers=api.auth)
            for path in (PREFIX, f"{PREFIX}/ref-1", f"{PREFIX}/ref-1/observations", f"{PREFIX}/ref-1/deliveries")
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 200, 200]
    assert all("url-token-secret" not in answer.text for answer in answers)
