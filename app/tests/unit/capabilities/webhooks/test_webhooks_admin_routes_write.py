"""The /api/v1/webhooks write routes: PATCH, disable, enable and replay.

The routes run over the real WebhookAdminService on seeded in-memory tables, under a static
Authorizer that grants webhooks.admin. Assertions cover the conditional-request statuses (428 with no
If-Match on PATCH, 412 for a stale, weak or never-issued tag, ``*`` honoured), the field mask taken
from the fields present, the 400 and 422 refusals, the ETag of the written revision, the 404 and 409
problems, and the audit caller the routes build (the actor, the api surface, the client address).
"""

from typing import Any

import pytest

from capabilities.audit.api import AuditOutcome, AuditSurface
from capabilities.webhooks.domain.inbox import ItemState
from tests.unit.capabilities.webhooks.admin_fakes import TENANT, admin, stored_instance, stored_item
from tests.unit.capabilities.webhooks.admin_route_fakes import ADMIN_ACTOR, CLIENT_HOST, PREFIX, routes

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("route_configuration")]

DELIVERY_ID = "ZGVsaXZlcnktMQ"  # URL-safe base64 of the seeded delivery id "delivery-1"


def _patch(api: Any, body: dict[str, Any], if_match: str | None = '"3"') -> Any:
    headers = {**api.auth, **({"If-Match": if_match} if if_match is not None else {})}
    return api.client.patch(f"{PREFIX}/ref-1", json=body, headers=headers)


def test_patch_without_if_match_answers_428_and_writes_nothing() -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = _patch(api, {"name": "renamed"}, if_match=None)

    assert response.status_code == 428
    assert response.json()["type"] == "urn:problem:precondition-required"
    assert made.stored()["name"] == "budgets"


@pytest.mark.parametrize(
    "if_match", ['"2"', 'W/"3"', '"0003"', '"abc"', "garbage"], ids=["stale", "weak", "noncanonical", "unissued", "malformed"]
)
def test_patch_with_a_false_condition_answers_412(if_match: str) -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = _patch(api, {"name": "renamed"}, if_match=if_match)

    assert response.status_code == 412
    assert response.json()["type"] == "urn:problem:precondition-failed"
    assert made.stored()["revision"] == 3


@pytest.mark.parametrize("if_match", ['"3"', '"1", "3"', "*"], ids=["current", "list", "any"])
def test_patch_writes_the_fields_present_and_answers_the_new_etag(if_match: str) -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = _patch(api, {"name": "renamed", "reason": "clearer name"}, if_match=if_match)

    assert response.status_code == 200, response.text
    assert response.headers["ETag"] == '"4"'
    assert (response.json()["etag"], response.json()["name"]) == ('"4"', "renamed")
    stored = made.stored()
    assert (stored["name"], stored["protocol"], stored["sender_kinds"]) == ("renamed", "aws_sns", ["budget-alert"])
    (event,) = made.audit.events
    assert (event.actor, event.surface, event.source_address) == (ADMIN_ACTOR, AuditSurface.API, CLIENT_HOST)
    assert (event.outcome, event.reason) == (AuditOutcome.APPLIED, "clearer name")


def test_patch_header_lines_are_read_as_one_list() -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        headers = [("If-Match", '"1"'), ("If-Match", '"3"'), *api.auth.items()]
        response = api.client.patch(f"{PREFIX}/ref-1", json={"name": "renamed"}, headers=headers)

    assert response.status_code == 200


def test_patch_sets_an_owner_from_its_nested_fields() -> None:
    owner = {"team": "platform", "contact": {"system": "slack", "tenant": TENANT, "conversation_id": "C-NEW"}}
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = _patch(api, {"owner": owner})

    assert response.status_code == 200, response.text
    assert response.json()["owner"] == owner


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({}, 400),
        ({"reason": "nothing else"}, 400),
        (
            {
                "owner": {
                    "team": "someone@example.invalid",
                    "contact": {"system": "slack", "tenant": TENANT, "conversation_id": "C"},
                }
            },
            400,
        ),
        ({"protocol": "carrier_pigeon"}, 400),
        ({"state": "disabled"}, 422),
        ({"sender_kinds": None}, 422),
        ({"owner": {"team": "sre", "contact": {"system": "fax", "tenant": TENANT, "conversation_id": "C"}}}, 422),
    ],
    ids=["empty", "reason-only", "person-owner", "protocol", "state-field", "null-list", "unknown-system"],
)
def test_patch_refuses_a_body_that_names_no_valid_change(body: dict[str, Any], status: int) -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = _patch(api, body)

    assert response.status_code == status, response.text
    assert made.stored()["revision"] == 3


def test_patch_of_an_unknown_instance_answers_404_saying_so() -> None:
    with routes(admin()) as api:
        response = _patch(api, {"name": "renamed"})

    assert response.status_code == 404
    assert response.json()["detail"] == "no such instance"


def test_patch_of_an_unreadable_record_answers_409() -> None:
    made = admin(stored_instance("ref-1", state="paused"))
    with routes(made) as api:
        response = _patch(api, {"name": "renamed"})

    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem:invalid-state"


def test_disable_without_if_match_writes_state_and_answers_the_etag() -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = api.client.post(f"{PREFIX}/ref-1/disable", headers=api.auth)

    assert response.status_code == 200, response.text
    assert (response.json()["state"], response.headers["ETag"]) == ("disabled", '"4"')
    assert made.stored()["state"] == "disabled"


def test_enable_of_an_active_instance_writes_nothing_and_answers_the_current_etag() -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = api.client.post(f"{PREFIX}/ref-1/enable", json={"reason": "back"}, headers=api.auth)

    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert made.audit.events == []


@pytest.mark.parametrize(("if_match", "status"), [('"3"', 200), ('"2"', 412), ("*", 200)], ids=["current", "stale", "any"])
def test_disable_checks_an_if_match_when_given(if_match: str, status: int) -> None:
    made = admin(stored_instance("ref-1"))
    with routes(made) as api:
        response = api.client.post(f"{PREFIX}/ref-1/disable", headers={**api.auth, "If-Match": if_match})

    assert response.status_code == status


def test_disable_and_enable_of_an_unknown_instance_answer_404() -> None:
    with routes(admin()) as api:
        responses = [api.client.post(f"{PREFIX}/missing/{action}", headers=api.auth) for action in ("disable", "enable")]

    assert [(response.status_code, response.json()["detail"]) for response in responses] == [
        (404, "no such instance"),
        (404, "no such instance"),
    ]


def test_replay_makes_a_dead_delivery_due_and_answers_its_view() -> None:
    made = admin(stored_instance("ref-1"), inbox=[stored_item("delivery-1", state=ItemState.DEAD)])
    with routes(made) as api:
        response = api.client.post(f"{PREFIX}/ref-1/deliveries/{DELIVERY_ID}/replay", json={"reason": "fixed"}, headers=api.auth)

    assert response.status_code == 200, response.text
    assert (response.json()["id"], response.json()["state"]) == (DELIVERY_ID, "retry")
    assert "ETag" not in response.headers


@pytest.mark.parametrize(
    ("ref", "delivery", "state", "status", "detail"),
    [
        ("missing", DELIVERY_ID, ItemState.DEAD, 404, "no such instance"),
        ("ref-1", "bm9uZQ", ItemState.DEAD, 404, "no such delivery"),
        ("ref-1", DELIVERY_ID, ItemState.DONE, 409, None),
    ],
    ids=["instance", "delivery", "done"],
)
def test_replay_refuses_what_it_cannot_replay(ref: str, delivery: str, state: ItemState, status: int, detail: str | None) -> None:
    made = admin(stored_instance("ref-1"), inbox=[stored_item("delivery-1", state=state)])
    with routes(made) as api:
        response = api.client.post(f"{PREFIX}/{ref}/deliveries/{delivery}/replay", headers=api.auth)

    assert response.status_code == status
    if detail is not None:
        assert response.json()["detail"] == detail
