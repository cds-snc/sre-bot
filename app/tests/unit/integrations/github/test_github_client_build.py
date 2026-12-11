"""Tests for ``build_github_client``, the GitHub vendor client factory, and its app authentication.

The factory is given a real ``GitHubSettings`` (``model_construct``, so no configuration files
are needed) listing two organisations and carrying a throwaway RSA key. Construction is observed
through a recording stand-in for ``httpx.AsyncHTTPTransport`` (the SDK edge). The authentication
flow runs against an ``httpx.MockTransport`` that plays GitHub: it answers the installation lookup
for each organisation the app is installed on, the token exchange with a token naming the
installation, and records every request, so the assertions read what reached the wire: the app
JWT the lookup and exchange carry (verified with the public key) and the token each API call
carries. Nothing reaches the network.
"""

import asyncio
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

import httpx
import jwt
import pytest
from pydantic import SecretStr

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from integrations.github.client import build_github_client, classify_github_error
from integrations.github.settings import GitHubSettings, GitHubTenant
from tests.unit.integrations.github.conftest import API_URL, APP_ID, ORGANIZATIONS, private_key_pem, public_key_pem

pytestmark = pytest.mark.unit

_TENANT = GitHubTenant(app_id=APP_ID, organizations=ORGANIZATIONS, api_url=API_URL)
_INSTALLATIONS = {"cds-snc": 111, "cds-snc-sandbox": 222}


def _settings(
    *,
    tenant: GitHubTenant | None = _TENANT,
    private_key: str | None = None,
    timeout_seconds: float = 30.0,
    connect_retries: int = 2,
) -> GitHubSettings:
    key = private_key if private_key is not None else (private_key_pem() if tenant else "")
    return GitHubSettings.model_construct(
        tenant=tenant, private_key=SecretStr(key), timeout_seconds=timeout_seconds, connect_retries=connect_retries
    )


class _FakeGitHub:
    """Plays GitHub's installation lookup and token exchange; answers every other request with 200."""

    def __init__(
        self,
        installations: Mapping[str, int] = _INSTALLATIONS,
        lifetime_seconds: float = 3600,
        exchange_status: int = 201,
        lookup_body: object = None,
        exchange_body: object = None,
    ) -> None:
        self.installations = installations
        self.lifetime_seconds = lifetime_seconds
        self.exchange_status = exchange_status
        self.lookup_body = lookup_body
        self.exchange_body = exchange_body
        self.requests: list[httpx.Request] = []
        self.issued = 0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        """Yield to the event loop before answering, as a real round trip does, so concurrent calls interleave."""
        await asyncio.sleep(0)
        return self(request)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/api/v3")
        if path.startswith("/orgs/") and path.endswith("/installation"):
            installation_id = self.installations.get(path.split("/")[2])
            if installation_id is None:
                return httpx.Response(404, json={"message": "Not Found"})
            if self.lookup_body is not None:
                return httpx.Response(200, json=self.lookup_body)
            return httpx.Response(200, json={"id": installation_id})
        if path.startswith("/app/installations/"):
            if self.exchange_status != 201:
                return httpx.Response(self.exchange_status, json={"message": "Bad credentials"})
            if self.exchange_body is not None:
                return httpx.Response(201, json=self.exchange_body)
            self.issued += 1
            expires_at = datetime.fromtimestamp(time.time() + self.lifetime_seconds, UTC)
            token = f"ghs_{path.split('/')[3]}_{self.issued}"
            return httpx.Response(201, json={"token": token, "expires_at": expires_at.isoformat()})
        return httpx.Response(200, json={"ok": True})

    def _matching(self, suffix: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path.endswith(suffix)]

    @property
    def lookups(self) -> list[httpx.Request]:
        return self._matching("/installation")

    @property
    def exchanges(self) -> list[httpx.Request]:
        return self._matching("/access_tokens")

    @property
    def api_calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if not r.url.path.endswith(("/installation", "/access_tokens"))]


@pytest.fixture
def fake_github(monkeypatch: pytest.MonkeyPatch) -> Callable[..., _FakeGitHub]:
    """Route the factory's transport to a fake GitHub; returns a builder for the fake."""

    def install(**kwargs: Any) -> _FakeGitHub:
        fake = _FakeGitHub(**kwargs)
        monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda **_: httpx.MockTransport(fake.handle))
        return fake

    return install


def _app_claims(request: httpx.Request) -> dict[str, Any]:
    scheme, _, app_jwt = request.headers["Authorization"].partition(" ")
    assert scheme == "Bearer"
    return jwt.decode(app_jwt, public_key_pem(), algorithms=["RS256"])


def test_the_client_targets_the_tenant_api_with_the_versioned_headers() -> None:
    client = build_github_client("cds-snc", _settings())

    assert isinstance(client, httpx.AsyncClient)
    assert str(client.base_url).rstrip("/") == API_URL
    assert client.headers["Accept"] == "application/vnd.github+json"
    assert client.headers["X-GitHub-Api-Version"] == "2022-11-28"
    assert "Authorization" not in client.headers


def test_the_timeout_and_connect_retries_are_set_once_at_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    """The retry policy is set at construction beside the per-attempt timeout."""
    built: list[dict[str, Any]] = []
    real_transport = httpx.AsyncHTTPTransport

    def recording_transport(**kwargs: Any) -> httpx.AsyncHTTPTransport:
        built.append(kwargs)
        return real_transport(**kwargs)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", recording_transport)

    client = build_github_client("cds-snc", _settings(timeout_seconds=12.0, connect_retries=3))

    assert built == [{"retries": 3}]
    assert client.timeout == httpx.Timeout(12.0)


def test_a_missing_tenant_is_a_programming_error() -> None:
    """Consumers check the tenant first; reaching the factory without one is a bug, not an outcome."""
    with pytest.raises(ValueError, match="not configured"):
        build_github_client("cds-snc", _settings(tenant=None))


def test_an_organisation_not_listed_is_a_programming_error() -> None:
    """Consumers pick from the configured organisations; the app never acts in another one."""
    with pytest.raises(ValueError, match="'someone-else'"):
        build_github_client("someone-else", _settings())


async def test_construction_fetches_nothing(fake_github: Callable[..., _FakeGitHub]) -> None:
    fake = fake_github()

    async with build_github_client("cds-snc", _settings()):
        pass

    assert fake.requests == []


async def test_the_first_call_looks_up_the_installation_and_exchanges_a_signed_app_jwt(
    fake_github: Callable[..., _FakeGitHub],
) -> None:
    """The lookup and the exchange carry an RS256 JWT issued by the app; the call carries the token."""
    fake = fake_github()

    async with build_github_client("cds-snc", _settings()) as client:
        response = await client.get("/orgs/cds-snc/blocks/someone")

    assert response.status_code == 200
    (lookup,) = fake.lookups
    (exchange,) = fake.exchanges
    assert lookup.url.path == "/api/v3/orgs/cds-snc/installation"
    assert exchange.url.path == "/api/v3/app/installations/111/access_tokens"
    for request in (lookup, exchange):
        claims = _app_claims(request)
        assert claims["iss"] == str(APP_ID)
        assert claims["exp"] - claims["iat"] <= 600
    (call,) = fake.api_calls
    assert call.headers["Authorization"] == "Bearer ghs_111_1"


async def test_each_organisation_acts_through_its_own_installation(fake_github: Callable[..., _FakeGitHub]) -> None:
    """One app, one client per organisation: each call carries its organisation's installation token."""
    fake = fake_github()

    for org in ORGANIZATIONS:
        async with build_github_client(org, _settings()) as client:
            await client.put(f"/orgs/{org}/blocks/someone")

    assert [r.url.path for r in fake.exchanges] == [
        "/api/v3/app/installations/111/access_tokens",
        "/api/v3/app/installations/222/access_tokens",
    ]
    assert [r.headers["Authorization"] for r in fake.api_calls] == ["Bearer ghs_111_1", "Bearer ghs_222_2"]


async def test_the_organisation_is_matched_case_insensitively(fake_github: Callable[..., _FakeGitHub]) -> None:
    fake = fake_github()

    async with build_github_client("CDS-SNC", _settings()) as client:
        await client.get("/orgs/cds-snc")

    assert [r.url.path for r in fake.lookups] == ["/api/v3/orgs/cds-snc/installation"]


async def test_the_installation_and_token_are_reused_until_the_token_nears_expiry(
    fake_github: Callable[..., _FakeGitHub],
) -> None:
    fake = fake_github(lifetime_seconds=3600)

    async with build_github_client("cds-snc", _settings()) as client:
        for _ in range(3):
            await client.get("/orgs/cds-snc")

    assert (len(fake.lookups), len(fake.exchanges)) == (1, 1)
    assert {call.headers["Authorization"] for call in fake.api_calls} == {"Bearer ghs_111_1"}


async def test_a_token_inside_the_refresh_margin_is_replaced_without_a_second_lookup(
    fake_github: Callable[..., _FakeGitHub],
) -> None:
    """A token expiring within the refresh margin is never sent; the installation id is kept."""
    fake = fake_github(lifetime_seconds=30)

    async with build_github_client("cds-snc", _settings()) as client:
        await client.get("/orgs/cds-snc")
        await client.get("/orgs/cds-snc")

    assert (len(fake.lookups), len(fake.exchanges)) == (1, 2)
    assert [call.headers["Authorization"] for call in fake.api_calls] == ["Bearer ghs_111_1", "Bearer ghs_111_2"]


async def test_a_key_with_escaped_newlines_signs_the_app_jwt(fake_github: Callable[..., _FakeGitHub]) -> None:
    """A PEM held on one line with literal \\n escapes, as an environment value often is, still signs."""
    fake = fake_github()
    one_line = private_key_pem().replace("\n", "\\n")

    async with build_github_client("cds-snc", _settings(private_key=one_line)) as client:
        await client.get("/orgs/cds-snc")

    (exchange,) = fake.exchanges
    assert _app_claims(exchange)["iss"] == str(APP_ID)


async def test_an_organisation_without_the_app_installed_is_not_found(fake_github: Callable[..., _FakeGitHub]) -> None:
    """The lookup's 404 surfaces before any token or call, and classifies as not found."""
    fake = fake_github(installations={"cds-snc": 111})

    async with build_github_client("cds-snc-sandbox", _settings()) as client:
        with pytest.raises(httpx.HTTPStatusError) as raised:
            await client.get("/orgs/cds-snc-sandbox")

    assert (fake.exchanges, fake.api_calls) == ([], [])
    assert classify_github_error(raised.value) == (OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND, None)


async def test_a_refused_exchange_raises_a_classifiable_error_and_sends_no_call(
    fake_github: Callable[..., _FakeGitHub],
) -> None:
    fake = fake_github(exchange_status=401)

    async with build_github_client("cds-snc", _settings()) as client:
        with pytest.raises(httpx.HTTPStatusError) as raised:
            await client.get("/orgs/cds-snc")

    assert fake.api_calls == []
    assert classify_github_error(raised.value) == (OperationStatus.UNAUTHORIZED, ErrorCode.UNAUTHENTICATED, None)


async def test_concurrent_first_calls_share_one_lookup_and_one_exchange(fake_github: Callable[..., _FakeGitHub]) -> None:
    """Requests racing on a fresh client wait for one refresh instead of each minting a token."""
    fake = fake_github()

    async with build_github_client("cds-snc", _settings()) as client:
        await asyncio.gather(*(client.get(f"/orgs/cds-snc/blocks/user-{n}") for n in range(5)))

    assert (len(fake.lookups), len(fake.exchanges)) == (1, 1)
    assert {call.headers["Authorization"] for call in fake.api_calls} == {"Bearer ghs_111_1"}


@pytest.mark.parametrize(
    ("lookup_body", "exchange_body"),
    [
        ({"account": {"login": "cds-snc"}}, None),
        ({"id": "111"}, None),
        ([], None),
        (None, {"expires_at": "2030-01-01T00:00:00Z"}),
        (None, {"token": "ghs_x"}),
        (None, {"token": "ghs_x", "expires_at": "soon"}),
        (None, {"token": "ghs_x", "expires_at": "2030-01-01T00:00:00"}),
    ],
)
async def test_a_malformed_auth_response_is_an_invalid_response_and_sends_no_call(
    fake_github: Callable[..., _FakeGitHub], lookup_body: object, exchange_body: object
) -> None:
    """A lookup or exchange body missing its id, token or a zoned expiry classifies like unparseable JSON."""
    fake = fake_github(lookup_body=lookup_body, exchange_body=exchange_body)

    async with build_github_client("cds-snc", _settings()) as client:
        with pytest.raises(Exception) as raised:
            await client.get("/orgs/cds-snc")

    assert fake.api_calls == []
    assert classify_github_error(raised.value) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_RESPONSE, None)
