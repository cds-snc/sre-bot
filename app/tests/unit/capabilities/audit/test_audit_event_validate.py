"""Behavior tests for the audit record shape: the event refuses a malformed record when built.

Each test builds an event directly and asserts it is accepted or refused with ValueError, since
a malformed audit record is a programming error in its emitter, not a runtime condition.
"""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from capabilities.audit.api import AuditEvent, AuditOutcome, AuditSurface, AuditTarget, neutralise_reason
from contracts.operations import ErrorCode
from contracts.security import ActorKind, ActorReference

pytestmark = pytest.mark.unit

ACTOR = ActorReference(kind=ActorKind.USER, issuer="https://idp.test.invalid", subject="user:default/someone")
TARGET = AuditTarget(kind="webhook_instance", id="instance-1", revision=3)
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def _event(**changes: object) -> AuditEvent:
    values: dict[str, object] = {
        "actor": ACTOR,
        "action": "webhooks.instance.update",
        "target": TARGET,
        "outcome": AuditOutcome.APPLIED,
        "surface": AuditSurface.API,
        "occurred_at": NOW,
    }
    values.update(changes)
    return AuditEvent(**values)  # type: ignore[arg-type]


def test_an_applied_event_needs_no_error_code() -> None:
    event = _event(source_address="192.0.2.10", reason="rotate after a leak")

    assert event.outcome is AuditOutcome.APPLIED
    assert event.error_code is None


@pytest.mark.parametrize("outcome", [AuditOutcome.REFUSED, AuditOutcome.FAILED])
def test_a_refused_or_failed_event_carries_its_error_code(outcome: AuditOutcome) -> None:
    assert _event(outcome=outcome, error_code=ErrorCode.INVALID_STATE_TRANSITION).error_code == "INVALID_STATE_TRANSITION"
    with pytest.raises(ValueError, match="error_code"):
        _event(outcome=outcome)


def test_an_error_code_outside_the_registry_is_refused() -> None:
    """A refused or failed record names a registered code (operation-result.md), so a typo never reaches the trail."""
    with pytest.raises(ValueError, match="registry"):
        _event(outcome=AuditOutcome.REFUSED, error_code="NOT_A_REGISTERED_CODE")


def test_a_registered_code_given_as_text_is_kept_as_the_registry_member() -> None:
    event = _event(outcome=AuditOutcome.FAILED, error_code="RATE_LIMITED")

    assert event.error_code is ErrorCode.RATE_LIMITED


def test_an_applied_event_refuses_an_error_code() -> None:
    with pytest.raises(ValueError, match="error_code"):
        _event(error_code=ErrorCode.INVALID_STATE_TRANSITION)


@pytest.mark.parametrize("action", ["Webhooks.update", "webhooks", "webhooks..update", "webhooks:admin", "a" * 200])
def test_the_action_follows_the_permission_id_grammar(action: str) -> None:
    """Lowercase dotted names whose first segment is the emitting entry point's root, as permission ids."""
    with pytest.raises(ValueError, match="action"):
        _event(action=action)


def test_the_time_is_timezone_aware_and_stored_in_utc() -> None:
    eastern = timezone(timedelta(hours=-5))

    assert _event(occurred_at=NOW.astimezone(eastern)).occurred_at == NOW
    assert _event(occurred_at=NOW.astimezone(eastern)).occurred_at.tzinfo is UTC
    with pytest.raises(ValueError, match="occurred_at"):
        _event(occurred_at=NOW.replace(tzinfo=None))


@pytest.mark.parametrize("surface", [AuditSurface.CHAT, AuditSurface.JOB, AuditSurface.WEBHOOK])
def test_only_the_api_surface_carries_a_source_address(surface: AuditSurface) -> None:
    assert _event(surface=surface).source_address is None
    with pytest.raises(ValueError, match="source_address"):
        _event(surface=surface, source_address="192.0.2.10")


def test_a_target_has_a_kind_and_an_id_and_no_negative_revision() -> None:
    assert AuditTarget(kind="webhook_instance", id="x").revision is None
    for kind, target_id, revision in (("", "x", None), ("webhook_instance", "", None), ("webhook_instance", "x", -1)):
        with pytest.raises(ValueError):
            AuditTarget(kind=kind, id=target_id, revision=revision)


def test_the_reason_is_one_line_without_hidden_characters() -> None:
    """Line breaks, tabs and Unicode line separators collapse to one space; controls and bidi marks go (CWE-117)."""
    raw = "rotate\r\nafter\ta leak ‮evil​\x07 "

    assert neutralise_reason(raw, max_chars=100) == "rotate after a leak evil"


def test_the_reason_is_capped_with_an_ellipsis() -> None:
    assert neutralise_reason("abcdefghij", max_chars=5) == "abcd…"
    assert neutralise_reason("abcde", max_chars=5) == "abcde"


def test_a_blank_reason_is_no_reason() -> None:
    assert neutralise_reason(" \n\t​", max_chars=10) is None
