"""The /api/v1/oncall routes: swaps of a rotation's shifts and declared time off.

The app mounts the plugin's routes through its register_routes hook with the host problem handler.
Its lifespan registers a JwtAuthenticator over a runtime key and an Authorizer: a static one granting
oncall.rotation.manage to the test token's actor, or the host's over the declared permission and no
role, as every deployment runs until a role is granted. ``get_rotation_desk`` is overridden with a
desk over the real RotationAdmin on in-memory managed content (managed_fixtures) with a settable
clock, so refusals come from the kinds' checks and the writer. Assertions cover each status the
routes map (200, 201, 204, 401, 403, 404, 409 with its reason, 412, 422), the ETag, and the audit
caller the routes build.
"""

from collections.abc import AsyncGenerator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

import pytest
import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditSurface
from capabilities.oncall import plugin
from capabilities.oncall.domain import MANAGE_PERMISSION
from capabilities.oncall.entrypoints.http_admin import get_rotation_desk
from capabilities.oncall.service.desk import RotationDesk
from contracts.security import ActorKind, ActorReference, Authenticator, Authorizer
from server.problems import install_problem_handler
from server.security.authenticator import JwtAuthenticator
from server.security.authorizer import HostAuthorizer
from tests.fixtures.bearer_tokens import TEST_ISSUER, TEST_SUBJECT, generate_ec_key, issuer_settings, mint, stubbed_jwks_manager
from tests.fixtures.static_authorizer import StaticAuthorizer
from tests.unit.capabilities.oncall.managed_fixtures import HANDLE, WORKSPACE, Clock, build_admin, local

pytestmark = pytest.mark.unit

PREFIX = "/api/v1/oncall"
API_ACTOR = ActorReference(ActorKind.USER, TEST_ISSUER, TEST_SUBJECT)
CLIENT_HOST = "198.51.100.7"
BOBS_WEEK = date(2027, 1, 11)


@dataclass
class Api:
    client: TestClient
    auth: dict[str, str]
    audit: InMemoryAuditTrail
    clock: Clock


@contextmanager
def api(*, granted: bool = True, now: date = date(2027, 1, 6)) -> Iterator[Api]:
    """A started client over a desk whose clock reads noon on ``now`` in Toronto."""
    clock = Clock(local(now, 12))
    audit = InMemoryAuditTrail()
    desk = RotationDesk(build_admin(clock, audit=audit, granted=(API_ACTOR,)), notices=None, workspace=WORKSPACE, clock=clock)
    key = generate_ec_key()
    settings = issuer_settings()
    authorizer: Authorizer = (
        StaticAuthorizer([(API_ACTOR, MANAGE_PERMISSION)])
        if granted
        else HostAuthorizer({p.id: p for p in plugin.register_permissions()}, {}, membership=None)
    )

    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        registry.register_value(
            Authenticator, JwtAuthenticator(stubbed_jwks_manager(settings, key.public_key()), settings, "local")
        )
        registry.register_value(Authorizer, authorizer)
        yield

    app = FastAPI(lifespan=lifespan)
    install_problem_handler(app)
    plugin.register_routes(app)
    app.dependency_overrides[get_rotation_desk] = lambda: desk
    with TestClient(app, client=(CLIENT_HOST, 50000)) as client:
        yield Api(client, {"Authorization": f"Bearer {mint(key)}"}, audit, clock)


def _put(a: Api, shift: date, substitute: str, if_match: str | None = None, handle: str = HANDLE):  # type: ignore[no-untyped-def]
    headers = {**a.auth, **({"If-Match": if_match} if if_match else {})}
    return a.client.put(f"{PREFIX}/rotations/{handle}/overrides/{shift}", json={"substitute": substitute}, headers=headers)


def test_a_future_week_is_swapped_whole_with_its_etag_and_audited_as_an_api_call() -> None:
    with api() as a:
        response = _put(a, BOBS_WEEK, "UCAROL")

    assert response.status_code == 200, response.text
    body = response.json()
    assert response.headers["ETag"] == body["etag"] == '"1"'
    assert body["handovers"] == [{"at": None, "person": {"issuer": WORKSPACE, "subject": "UCAROL"}}]
    (event,) = a.audit.events
    assert (event.actor, event.surface, event.source_address) == (API_ACTOR, AuditSurface.API, CLIENT_HOST)


def test_the_list_shows_each_swap_with_its_version() -> None:
    with api() as a:
        _put(a, BOBS_WEEK, "UCAROL")
        response = a.client.get(f"{PREFIX}/rotations/{HANDLE}/overrides", headers=a.auth)

    assert response.status_code == 200
    ((swap),) = response.json()["swaps"]
    assert (swap["shift"], swap["version"], swap["etag"]) == ("2027-01-11", 1, '"1"')


def test_if_match_on_the_live_version_replaces_and_a_stale_one_is_412() -> None:
    with api() as a:
        _put(a, BOBS_WEEK, "UCAROL")
        stale = _put(a, BOBS_WEEK, "UALICE", if_match='"7"')
        live = _put(a, BOBS_WEEK, "UALICE", if_match='"1"')
        unissued = _put(a, BOBS_WEEK, "UBOB", if_match='"abc"')

    assert stale.status_code == 412
    assert stale.json()["type"] == "urn:problem:precondition-failed"
    assert (live.status_code, live.headers["ETag"]) == (200, '"2"')
    assert unissued.status_code == 412


def test_if_match_any_needs_a_live_swap() -> None:
    with api() as a:
        response = _put(a, BOBS_WEEK, "UCAROL", if_match="*")

    assert response.status_code == 412


@pytest.mark.parametrize(
    ("shift", "substitute", "detail"),
    [
        (BOBS_WEEK, "UNOBODY", "The substitute is not on this rotation."),
        (date(2027, 1, 12), "UCAROL", "No shift of this rotation starts on that day."),
    ],
    ids=["off-roster", "mid-shift-date"],
)
def test_a_refused_swap_is_409_with_the_reason(shift: date, substitute: str, detail: str) -> None:
    with api() as a:
        response = _put(a, shift, substitute)

    assert response.status_code == 409, response.text
    assert (response.json()["type"], response.json()["detail"]) == ("urn:problem:invalid-state", detail)


def test_a_past_shift_is_409() -> None:
    with api(now=date(2027, 1, 20)) as a:
        response = _put(a, BOBS_WEEK, "UCAROL")

    assert (response.status_code, response.json()["detail"]) == (409, "The shift is over; a past shift never changes.")


def test_on_the_shift_in_progress_the_swap_applies_from_now_and_cannot_be_removed() -> None:
    """Wednesday of Bob's week: Carol covers from now; the removal is refused, the swap back is not."""
    with api(now=date(2027, 1, 13)) as a:
        swapped = _put(a, BOBS_WEEK, "UCAROL")
        removed = a.client.delete(f"{PREFIX}/rotations/{HANDLE}/overrides/{BOBS_WEEK}", headers=a.auth)
        a.clock.now = local(date(2027, 1, 14), 12)
        back = _put(a, BOBS_WEEK, "UBOB")

    assert swapped.status_code == 200
    ((handover),) = swapped.json()["handovers"]
    assert handover["at"] is not None and handover["person"]["subject"] == "UCAROL"
    assert removed.status_code == 409
    assert "swap it back to the scheduled member" in removed.json()["detail"]
    assert [h["person"]["subject"] for h in back.json()["handovers"]] == ["UCAROL", "UBOB"]


def test_a_future_swap_is_removed_with_204_and_an_absent_one_is_404() -> None:
    with api() as a:
        _put(a, BOBS_WEEK, "UCAROL")
        removed = a.client.delete(f"{PREFIX}/rotations/{HANDLE}/overrides/{BOBS_WEEK}", headers=a.auth)
        again = a.client.delete(f"{PREFIX}/rotations/{HANDLE}/overrides/{BOBS_WEEK}", headers=a.auth)

    assert removed.status_code == 204
    assert again.status_code == 404


def test_an_unknown_rotation_is_404() -> None:
    with api() as a:
        response = _put(a, BOBS_WEEK, "UCAROL", handle="no-such-rotation")
        listed = a.client.get(f"{PREFIX}/rotations/no-such-rotation/overrides", headers=a.auth)

    assert (response.status_code, listed.status_code) == (404, 404)


def test_a_caller_without_the_permission_is_403_and_without_a_token_401() -> None:
    with api(granted=False) as a:
        forbidden = _put(a, BOBS_WEEK, "UCAROL")
        anonymous = a.client.get(f"{PREFIX}/time-off")

    assert forbidden.status_code == 403
    assert anonymous.status_code == 401


def test_a_substitute_that_is_not_a_slack_user_id_is_422() -> None:
    with api() as a:
        response = _put(a, BOBS_WEEK, "carol@example.invalid")

    assert response.status_code == 422


def test_time_off_ending_before_it_starts_is_422() -> None:
    """A reversed range is refused while the body is validated, before any write."""
    with api() as a:
        response = a.client.post(
            f"{PREFIX}/time-off", json={"member": "UBOB", "first_day": "2027-01-13", "last_day": "2027-01-12"}, headers=a.auth
        )
    assert response.status_code == 422


def test_time_off_is_declared_listed_and_removed() -> None:
    with api() as a:
        created = a.client.post(
            f"{PREFIX}/time-off", json={"member": "UBOB", "first_day": "2027-01-12", "last_day": "2027-01-13"}, headers=a.auth
        )
        mine = a.client.get(f"{PREFIX}/time-off", params={"member": "UBOB"}, headers=a.auth)
        theirs = a.client.get(f"{PREFIX}/time-off", params={"member": "UALICE"}, headers=a.auth)
        removed = a.client.delete(f"{PREFIX}/time-off/{created.json()['id']}", headers=a.auth)
        again = a.client.delete(f"{PREFIX}/time-off/{created.json()['id']}", headers=a.auth)

    assert created.status_code == 201, created.text
    assert created.headers["ETag"] == '"1"'
    assert [item["first_day"] for item in mine.json()["time_off"]] == ["2027-01-12"]
    assert theirs.json()["time_off"] == []
    assert (removed.status_code, again.status_code) == (204, 404)


def test_time_off_for_someone_on_no_rotation_or_already_over_is_409() -> None:
    with api() as a:
        stranger = a.client.post(
            f"{PREFIX}/time-off", json={"member": "UNOBODY", "first_day": "2027-01-12", "last_day": "2027-01-13"}, headers=a.auth
        )
        past = a.client.post(
            f"{PREFIX}/time-off", json={"member": "UBOB", "first_day": "2027-01-01", "last_day": "2027-01-02"}, headers=a.auth
        )

    assert (stranger.status_code, stranger.json()["detail"]) == (409, "The member is on no rotation.")
    assert past.status_code == 409
