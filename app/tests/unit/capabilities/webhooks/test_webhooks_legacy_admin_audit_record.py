"""Unit tests for the audit records the legacy Slack webhook admin leaves when it creates, enables or disables.

The event builder is pure; the recorder runs over the in-memory RecordStore behind a fake scope
opener, and the stored audit item is read back, since that is what an auditor reads. The target is
the instance's reference, never its URL token.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.audit.settings import get_audit_settings
from capabilities.audit.store import audit_table
from capabilities.webhooks.domain.admin import CREATE_ACTION, DISABLE_ACTION, ENABLE_ACTION
from capabilities.webhooks.domain.legacy_admin import legacy_admin_event, toggle_action
from capabilities.webhooks.service import record_legacy_admin_change
from contracts.operations.codes import ErrorCode
from contracts.records import RecordQuery, RecordStore
from contracts.security import ActorKind, slack_actor_reference
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.services import FakeServiceScopeOpener
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
CALLER = AuditCaller(actor=slack_actor_reference(team_id="T0HOME", user_id="U0PERSON"), surface=AuditSurface.CHAT)
BODY = {"team": {"id": "T0WORKSPACE"}, "user": {"id": "U0PERSON", "team_id": "T0HOME"}}


@pytest.fixture(autouse=True)
def _audit_table(tmp_path: Path) -> Iterator[None]:
    """Add an empty [audit] table, so the trail writes to the default table name."""
    install_webhooks_files(tmp_path, base="[webhooks]\n[audit]\n")
    get_audit_settings.cache_clear()
    yield
    get_audit_settings.cache_clear()


def _stored(records: InMemoryRecordStore, instance_ref: str) -> list[dict[str, Any]]:
    stored = records.query(audit_table("sre_bot_audit_trail"), RecordQuery(partition=f"webhook_instance#{instance_ref}"))
    assert stored.is_success
    return list(stored.data or [])


def test_the_actions_follow_the_permission_grammar_and_reuse_the_admin_ones() -> None:
    assert CREATE_ACTION == "webhooks.instance.create"
    assert (toggle_action(True), toggle_action(False)) == (ENABLE_ACTION, DISABLE_ACTION)


def test_a_create_is_an_applied_record_by_the_slack_user_on_the_chat_surface() -> None:
    event = legacy_admin_event(CALLER, CREATE_ACTION, "ref-1", 1, NOW)

    assert event.action == "webhooks.instance.create"
    assert event.actor.identity == (ActorKind.USER, "slack:T0HOME", "U0PERSON")
    assert (event.target.kind, event.target.id, event.target.revision) == ("webhook_instance", "ref-1", 1)
    assert event.outcome is AuditOutcome.APPLIED
    assert event.surface is AuditSurface.CHAT
    assert event.error_code is None
    assert event.occurred_at == NOW


def test_a_failed_create_is_a_failed_record_with_its_code_and_no_revision() -> None:
    event = legacy_admin_event(CALLER, CREATE_ACTION, "ref-1", None, NOW, error_code=ErrorCode.CREATE_FAILED)

    assert event.outcome is AuditOutcome.FAILED
    assert event.error_code is ErrorCode.CREATE_FAILED
    assert event.target.revision is None


def test_the_recorder_stores_one_audit_item_under_the_instance() -> None:
    records = InMemoryRecordStore()
    scopes = FakeServiceScopeOpener({RecordStore: records})

    record_legacy_admin_change(scopes, BODY, DISABLE_ACTION, "ref-1", 4)

    [item] = _stored(records, "ref-1")
    assert item["action"] == "webhooks.instance.disable"
    assert item["surface"] == "chat"
    assert item["target_revision"] == 4
    assert (item["actor_issuer"], item["actor_subject"]) == ("slack:T0HOME", "U0PERSON")
    assert (scopes.opened, scopes.closed) == (1, 1)


def test_a_recorder_failure_never_raises() -> None:
    scopes = FakeServiceScopeOpener({})

    record_legacy_admin_change(scopes, BODY, ENABLE_ACTION, "ref-1", 2)

    assert (scopes.opened, scopes.closed) == (1, 1)


def test_a_user_without_their_own_workspace_is_issued_by_the_interactions_workspace() -> None:
    records = InMemoryRecordStore()

    record_legacy_admin_change(
        FakeServiceScopeOpener({RecordStore: records}),
        {"team": {"id": "T0WORKSPACE"}, "user": {"id": "U0PERSON"}},
        ENABLE_ACTION,
        "ref-1",
        2,
    )

    [item] = _stored(records, "ref-1")
    assert item["actor_issuer"] == "slack:T0WORKSPACE"


def test_an_unreadable_interaction_body_never_raises() -> None:
    records = InMemoryRecordStore()

    record_legacy_admin_change(FakeServiceScopeOpener({RecordStore: records}), {}, ENABLE_ACTION, "ref-1", 2)

    assert _stored(records, "ref-1") == []


def test_a_record_without_a_reference_is_named_unreferenced() -> None:
    records = InMemoryRecordStore()

    record_legacy_admin_change(FakeServiceScopeOpener({RecordStore: records}), BODY, ENABLE_ACTION, None, 2)

    [item] = _stored(records, "unreferenced")
    assert item["target_id"] == "unreferenced"
