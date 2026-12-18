"""Unit tests for ``AuditCaller``: who calls an audited service, on which surface, and from where.

Built directly, no stubs; the assertions check which combinations construction accepts.
"""

import pytest

from capabilities.audit.api import AuditCaller, AuditSurface, entrypoint_caller, job_caller
from contracts.security import ActorKind, ActorReference

pytestmark = pytest.mark.unit

ACTOR = ActorReference(kind=ActorKind.MACHINE, issuer="https://idp.test.invalid", subject="service:job")


def test_an_api_caller_keeps_its_source_address() -> None:
    caller = AuditCaller(actor=ACTOR, surface=AuditSurface.API, source_address="192.0.2.1")

    assert (caller.actor, caller.surface, caller.source_address) == (ACTOR, AuditSurface.API, "192.0.2.1")


@pytest.mark.parametrize("surface", [AuditSurface.CHAT, AuditSurface.JOB, AuditSurface.WEBHOOK])
def test_a_source_address_off_the_http_api_is_refused(surface: AuditSurface) -> None:
    """The audit record keeps a source address for the HTTP API only."""
    with pytest.raises(ValueError, match="source_address"):
        AuditCaller(actor=ACTOR, surface=surface, source_address="192.0.2.1")


def test_a_job_caller_is_the_bot_s_machine_actor_named_by_the_job_on_the_job_surface() -> None:
    """A scheduled job audits as one machine actor per job: issuer sre-bot, subject job:<job name>, no source address."""
    caller = job_caller("people.google_import")

    assert caller.actor == ActorReference(kind=ActorKind.MACHINE, issuer="sre-bot", subject="job:people.google_import")
    assert (caller.surface, caller.source_address) == (AuditSurface.JOB, None)


def test_a_job_caller_needs_a_job_name() -> None:
    with pytest.raises(ValueError, match="job name"):
        job_caller(" ")


def test_an_entrypoint_caller_is_the_bot_s_machine_actor_on_the_api_with_the_requesters_address() -> None:
    """An entry point acting on its own while serving a request audits as itself, keeping the requester's address."""
    caller = entrypoint_caller("backstage", "192.0.2.1")

    assert caller.actor == ActorReference(kind=ActorKind.MACHINE, issuer="sre-bot", subject="entrypoint:backstage")
    assert (caller.surface, caller.source_address) == (AuditSurface.API, "192.0.2.1")


def test_an_entrypoint_caller_needs_the_entry_points_name() -> None:
    with pytest.raises(ValueError, match="entry point"):
        entrypoint_caller(" ", None)
