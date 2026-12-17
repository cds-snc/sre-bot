"""The handover post job's entry point: one run in one service scope and one event loop.

Registered by the plugin as a leased interval job (decisions/reliability.md, Tier-2): one replica runs
each tick, and the claims inside the run keep a post from going out twice.
"""

import asyncio
from datetime import timedelta

from capabilities.oncall.providers import build_handover_announcer, get_handover_posts
from capabilities.oncall.settings import get_oncall_settings
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener

JOB_NAME = "oncall_handover_post"
INTERVAL = timedelta(minutes=5)


def run_handover_posts(scopes: ServiceScopeOpener) -> None:
    """Post every due handover once."""
    with scopes.create_scope() as services:
        asyncio.run(build_handover_announcer(services).run())


def register_handover_post_job(registry: BackgroundJobRegistry) -> bool:
    """Register the job when a rotation file has an enabled post; whether it was registered."""
    if not any(post.enabled for post in get_handover_posts().values()):
        return False
    scopes = registry.service_scopes

    def oncall_handover_post() -> None:
        run_handover_posts(scopes)

    registry.register_interval(
        job_name=JOB_NAME,
        every=INTERVAL,
        job=oncall_handover_post,
        lease_ttl=timedelta(seconds=get_oncall_settings().handover_post_lease_seconds),
    )
    return True
