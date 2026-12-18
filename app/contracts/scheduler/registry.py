"""Scheduler-agnostic registry Protocol every recurring job registers through."""

from collections.abc import Callable
from datetime import timedelta
from typing import Protocol

from contracts.services import ServiceScopeOpener


class BackgroundJobRegistry(Protocol):
    """Scheduler-agnostic registry boundary for recurring jobs.

    Feature plugins register through it, and so do the host's own jobs and the
    legacy jobs the scheduler still hand-imports: the host applies the error
    boundary and, for a Tier-2 job, the lease, so a registration declares its
    schedule and tier only (decisions/reliability.md).
    """

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        """Opens a per-invocation service scope for a job to resolve contracts in."""
        ...

    def register_daily(
        self,
        *,
        job_name: str,
        schedule: str,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
    ) -> None:
        """Register a job that runs once per day at ``schedule`` (``"HH:MM"``, UTC).

        The first run is at the next ``HH:MM`` after registration. ``lease_ttl`` as
        for ``register_interval``.
        """
        ...

    def register_interval(
        self,
        *,
        job_name: str,
        every: timedelta,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
        run_at_start: bool = False,
    ) -> None:
        """Register a job that runs repeatedly at the given interval.

        Tier-1: the first run is one interval after registration, so every deploy
        restarts the count; the next run is counted from the end of the previous one.
        Tier-2 with an interval longer than the scheduler's due check: the job is due
        one interval less the lease hold margin after the fleet's last start, recorded in the coordination store,
        and every replica checks it each due check, so a deploy neither restarts the
        count nor runs it again; an overdue job runs once (decisions/reliability.md).
        ``run_at_start`` True asks for one run when the scheduler starts instead, the
        next one interval after that run ends: for a Tier-1 job whose first result
        matters soon after a deploy, such as a per-replica copy of an external read.
        It runs on the scheduler thread, never holds startup, and a failure is handled
        like any other run. A Tier-2 job cannot ask for it: it is rejected with
        ``lease_ttl`` (decisions/reliability.md).
        ``lease_ttl`` None (the default) is Tier-1: the job runs on every replica. A
        value is Tier-2: each run first takes a lease of that length, so at most one
        replica runs it at a time. The lease only avoids duplicate runs; the job body
        must stay idempotent. The TTL comes from the job's own settings and is sized
        to its longest run (decisions/reliability.md); one under a second is rejected.
        After a short run, failed runs included, the lease is held until
        min(``lease_ttl``, ``every`` - the scheduler's lease hold margin) after the
        start, so another replica ticking a moment later does not run the same tick;
        the TTL stays the maximum hold, and a daily job holds its TTL. A Tier-2
        interval not longer than the margin is rejected.
        """
        ...
