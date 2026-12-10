"""Unit tests for ``AuditCaller``: who calls an audited service, on which surface, and from where.

Built directly, no stubs; the assertions check which combinations construction accepts.
"""

import pytest

from capabilities.audit.api import AuditCaller, AuditSurface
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
