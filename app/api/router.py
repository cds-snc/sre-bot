from urllib.parse import urlsplit

import structlog
from fastapi import APIRouter, Depends, Request

from api.routes.landing import router as landing_router
from api.routes.system import router as system_router
from api.v1.router import legacy_router
from api.v1.router import router as v1_router

logger = structlog.get_logger()

api_router = APIRouter()


def _referer_origin(referer: str | None) -> str | None:
    """The scheme and host of a ``Referer`` header, never its path or query, which may hold a URL credential."""
    if not referer:
        return None
    parts = urlsplit(referer)
    if not parts.scheme or not parts.hostname:
        return None
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}"


def log_legacy_calls(request: Request):
    """
    Log a warning message indicating that the legacy API is being used.
    This function is intended to be called when the legacy API is accessed.

    The line names the matched route template (OpenTelemetry ``http.route``), the query's
    keys and the referrer's origin, never the request path, a query value or the referrer's
    path: a legacy webhook path holds the sender's credential and a geolocate path the
    looked-up address (decisions/observability.md).
    """
    route = request.scope.get("route")
    log = logger.bind(
        route=getattr(route, "path_format", "unmatched"),
        method=request.method,
        query_keys=sorted(request.query_params.keys()),
        ip_address=request.client.host if request.client else "unknown",
        user_agent=request.headers.get("user-agent"),
        referer_origin=_referer_origin(request.headers.get("referer")),
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        authorization_present=bool(request.headers.get("authorization")),
    )
    log.warning("legacy_api_endpoint_accessed")


api_router.include_router(landing_router)
api_router.include_router(system_router)
api_router.include_router(legacy_router, dependencies=[Depends(log_legacy_calls)])
api_router.include_router(v1_router, prefix="/api/v1")
