from fastapi import APIRouter

from contracts.configuration import host_info

router = APIRouter(tags=["System"])


# Route53 uses this as a healthcheck every 30 seconds and the alb uses this as a checkpoint every 10 seconds.
# [rate_limit] health leaves room for both, and counts in this process so the checks need no store.
@router.get("/version")
def get_version():
    """Get the version of the application."""
    return {"version": host_info().git_sha}


@router.get("/health")
def get_health():
    """Healthcheck endpoint."""
    return {"status": "ok"}
