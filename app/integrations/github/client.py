"""GitHub vendor client: a GitHub App authenticated async httpx client factory and its error classifier.

One app is installed on each configured organisation and a client acts in one of them, so a
consumer that works across organisations builds one client per organisation. Operations on an
organisation (membership checks, blocking users) live with their consumer
(decisions/outbound-clients.md).
"""

import json
import time
from collections.abc import Generator
from datetime import UTC, datetime

import httpx
import jwt

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from integrations.github.settings import GitHubSettings, GitHubTenant, get_github_settings

_API_VERSION = "2022-11-28"  # a vendor protocol fact: the REST API version the calls are written against
_APP_JWT_LIFETIME_SECONDS = 540  # GitHub rejects an app JWT valid for more than 10 minutes
_CLOCK_DRIFT_SECONDS = 60  # issued-at backdated so a slow local clock is not refused
_REFRESH_MARGIN_SECONDS = 60
_VENDOR_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": _API_VERSION}


class _GitHubAppAuth(httpx.Auth):
    """Authenticate every request with the app's installation token for one organisation.

    On the first request the flow signs an RS256 app JWT, looks up the organisation's installation
    (``GET /orgs/{org}/installation``) and exchanges the JWT for an installation token
    (``POST /app/installations/{id}/access_tokens``). The installation id is kept for the client's
    life and the token reused until shortly before it expires; nothing is fetched at construction.
    The lookup and the exchange are extra requests in the same auth flow
    (https://www.python-httpx.org/advanced/authentication/).
    """

    requires_response_body = True

    def __init__(self, tenant: GitHubTenant, org: str, private_key: str) -> None:
        self._tenant = tenant
        self._org = org
        self._private_key = private_key.replace("\\n", "\n")
        self._installation_id: int | None = None
        self._token: str | None = None
        self._expires_at = 0.0

    def _app_jwt(self) -> str:
        now = int(time.time())
        claims = {
            "iss": str(self._tenant.app_id),
            "iat": now - _CLOCK_DRIFT_SECONDS,
            "exp": now + _APP_JWT_LIFETIME_SECONDS,
        }
        return jwt.encode(claims, self._private_key, algorithm="RS256")

    def _as_app(self, method: str, path: str, app_jwt: str) -> httpx.Request:
        return httpx.Request(
            method, f"{self._tenant.api_url}{path}", headers={**_VENDOR_HEADERS, "Authorization": f"Bearer {app_jwt}"}
        )

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        if self._token is None or time.time() >= self._expires_at - _REFRESH_MARGIN_SECONDS:
            app_jwt = self._app_jwt()
            if self._installation_id is None:
                response = yield self._as_app("GET", f"/orgs/{self._org}/installation", app_jwt)
                response.raise_for_status()
                self._installation_id = int(response.json()["id"])
            response = yield self._as_app("POST", f"/app/installations/{self._installation_id}/access_tokens", app_jwt)
            response.raise_for_status()
            body = response.json()
            self._token = body["token"]
            self._expires_at = datetime.fromisoformat(body["expires_at"]).astimezone(UTC).timestamp()
        request.headers["Authorization"] = f"Bearer {self._token}"
        yield request


def build_github_client(org: str, settings: GitHubSettings | None = None) -> httpx.AsyncClient:
    """Build a GitHub App authenticated httpx client acting in one configured organisation.

    ``org`` must be one of [github.tenant] organizations (case-insensitive). The app's
    installation on it is looked up on the first request, so an organisation the app is not
    installed on surfaces as a 404 there, classified as not found. The retry policy is set here,
    once: the transport retries a connection that never opened ([github] connect_retries), so a
    sent request is never repeated, beside the per-attempt timeout ([github] timeout_seconds). The
    caller checks the tenant first and manages the client's lifecycle (use it as an async context
    manager). No network I/O at construction.
    """
    settings = settings or get_github_settings()
    if settings.tenant is None:
        raise ValueError("GitHub is not configured: [github.tenant] is unset")
    login = settings.tenant.organization(org)
    if login is None:
        raise ValueError(f"GitHub organisation {org!r} is not in [github.tenant] organizations")
    return httpx.AsyncClient(
        base_url=settings.tenant.api_url,
        headers=_VENDOR_HEADERS,
        auth=_GitHubAppAuth(settings.tenant, login, settings.private_key.get_secret_value()),
        timeout=settings.timeout_seconds,
        transport=httpx.AsyncHTTPTransport(retries=settings.connect_retries),
    )


def classify_github_error(exc: Exception) -> tuple[OperationStatus, str | None, int | None]:
    """Classify expected httpx and body-parse failures from the GitHub API; propagate unknown exceptions.

    A 403 or 429 carrying ``Retry-After`` or an exhausted ``X-RateLimit-Remaining`` is a rate limit,
    with ``retry_after`` in seconds (from ``Retry-After``, else the ``X-RateLimit-Reset`` epoch);
    any other 403 is the app's permission refused.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        status_code = response.status_code
        if status_code in (403, 429) and _rate_limited(response):
            return OperationStatus.TRANSIENT_ERROR, ErrorCode.RATE_LIMITED, _retry_after(response)
        if status_code == 401:
            return OperationStatus.UNAUTHORIZED, ErrorCode.UNAUTHENTICATED, None
        if status_code == 403:
            return OperationStatus.UNAUTHORIZED, ErrorCode.FORBIDDEN, None
        if status_code == 404:
            return OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND, None
        if 500 <= status_code < 600:
            return OperationStatus.TRANSIENT_ERROR, ErrorCode.SERVER_ERROR, None
        return OperationStatus.PERMANENT_ERROR, ErrorCode.HTTP_ERROR, None
    if isinstance(exc, httpx.TimeoutException):
        return OperationStatus.TRANSIENT_ERROR, ErrorCode.TIMEOUT, None
    if isinstance(exc, httpx.HTTPError):
        return OperationStatus.TRANSIENT_ERROR, ErrorCode.CONNECTION_ERROR, None
    if isinstance(exc, json.JSONDecodeError):
        return OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_RESPONSE, None
    raise exc


def _rate_limited(response: httpx.Response) -> bool:
    return (
        response.status_code == 429 or "Retry-After" in response.headers or response.headers.get("X-RateLimit-Remaining") == "0"
    )


def _retry_after(response: httpx.Response) -> int | None:
    """Return the delay in seconds before retrying, or ``None`` when no header gives one."""
    value = response.headers.get("Retry-After")
    if value is not None:
        try:
            return int(value)
        except ValueError:
            return None
    reset = response.headers.get("X-RateLimit-Reset")
    if reset is not None:
        try:
            return max(0, int(reset) - int(time.time()))
        except ValueError:
            return None
    return None
