"""Audit-stream log lines carry the fields the Sentinel rule maps to each table's columns.

decisions/observability.md (Sentinel tables) lists, per table, the JSON field each column is read
from; the platform's subscription filter and the rule's data flows route lines by ``logger`` and
``event``. Each test renders real lines through the production logging pipeline (production mode,
the service identity's static fields, the ``[logging]`` slice of the base and ci files, the logger cache off so
no module logger keeps this configuration) into a buffer: an ``audit_event`` from the audit trail
over the in-memory record store, a ``webhook_sns_sender_unlisted`` security event from the SNS
sender floor, and a ``sentinel_legacy`` line from ``log_to_sentinel`` with its Data Collector post
stubbed. The expected mapping below is copied from the ADR, so a renamed, dropped or unmapped field
fails here, naming the field and the table, before Sentinel silently loses the column.
"""

import asyncio
import io
import json
import logging
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import structlog

from capabilities.audit.api import AuditEvent, AuditOutcome, AuditSurface, AuditTarget
from capabilities.audit.settings import AuditSettings
from capabilities.audit.store import RecordAuditTrail, audit_table
from capabilities.webhooks.domain.sns_senders import SnsSenderMode, SnsSenderPolicy
from capabilities.webhooks.service import report_sns_sender
from contracts.configuration import install_configuration_files
from contracts.operations import ErrorCode, OperationResult
from contracts.security import ActorKind, ActorReference
from infrastructure.logging import setup as logging_setup
from infrastructure.logging.formatters import mask_sensitive_data
from infrastructure.logging.settings import LoggingSettings
from infrastructure.records.in_memory import InMemoryRecordStore
from integrations.sentinel import client as sentinel
from integrations.sentinel.client import log_to_sentinel
from server.configuration.identity import IdentitySettings, build_service_identity
from server.configuration.loader import load_configuration_files
from tests.fixtures.logging_state import preserved_logging_state

pytestmark = pytest.mark.integration

AUDIT = "SREBot_Audit_CL"
SECURITY = "SREBot_SecurityEvents_CL"
LEGACY = "SREBot_LegacyEvents_CL"

# Columns every table reads from every line (observability.md, Sentinel tables).
_SHARED = {"Environment": "deployment.environment.name", "AppVersion": "service.version"}

# table -> column -> the JSON field the rule reads it from. RecordId on the security and legacy
# tables is the CloudWatch event id, which no line carries.
COLUMN_SOURCES: dict[str, dict[str, str]] = {
    AUDIT: _SHARED
    | {
        "RecordId": "event_id",
        "OccurredAt": "occurred_at",
        "Action": "action",
        "Outcome": "outcome",
        "Surface": "surface",
        "ActorKind": "actor_kind",
        "ActorIssuer": "actor_issuer",
        "ActorSubject": "actor_subject",
        "TargetKind": "target_kind",
        "TargetId": "target_id",
        "TargetRevision": "target_revision",
        "ErrorCode": "error_code",
        "SourceAddress": "source_address",
        "RequestId": "request_id",
        "Reason": "reason",
    },
    SECURITY: _SHARED | {"OccurredAt": "timestamp", "Event": "event", "Level": "level", "RequestId": "request_id"},
    LEGACY: _SHARED | {"OccurredAt": "timestamp", "Event": "event", "RequestId": "request_id", "Message": "sentinel_message"},
}

# What the subscription filter and the rule's data flows route each table's lines by.
ROUTING: dict[str, dict[str, str]] = {
    AUDIT: {"logger": "security_audit", "event": "audit_event"},
    SECURITY: {"logger": "security_audit"},
    LEGACY: {"logger": "sentinel_legacy"},
}

# Fields the pipeline adds to every line; the rule reads none of them beyond the mapped ones.
PIPELINE_FIELDS = frozenset({"logger", "timestamp", "level", "service.name", "service.instance.id"})
PIPELINE_PREFIXES = ("code.",)

# Message keys the legacy callers send that name more than ids (observability.md).
LEGACY_MESSAGE_KEYS = ("instance_ref", "channel", "user", "group")

MASK = "***REDACTED***"


def missing_fields(table: str, line: dict[str, Any]) -> list[str]:
    """Name each mapped column whose source field is absent from ``line``."""
    return [
        f"{table}.{column} reads {field!r}, missing from the {line.get('event')!r} line"
        for column, field in COLUMN_SOURCES[table].items()
        if field not in line
    ]


def unmapped_fields(table: str, line: dict[str, Any]) -> list[str]:
    """Name each field on ``line`` that no column of ``table`` reads and the pipeline did not add."""
    mapped = set(COLUMN_SOURCES[table].values()) | set(ROUTING[table])
    return [
        f"{field!r} on the {line.get('event')!r} line has no {table} column and would be dropped"
        for field in line
        if field not in mapped and field not in PIPELINE_FIELDS and not field.startswith(PIPELINE_PREFIXES)
    ]


@pytest.fixture
def rendered() -> Iterator[io.StringIO]:
    """Configure the real production pipeline into a buffer, with request_id bound as the middleware binds it."""
    with preserved_logging_state(), pytest.MonkeyPatch.context() as patch:
        patch.setattr(logging_setup, "_is_test_environment", lambda: False)
        configure = structlog.configure
        patch.setattr(structlog, "configure", lambda **kw: configure(**{**kw, "cache_logger_on_first_use": False}))
        install_configuration_files(load_configuration_files("ci"))
        identity = IdentitySettings(environment="production", git_sha=secrets.token_hex(20))
        logging_setup.configure_logging(
            "production", LoggingSettings(), static_fields=build_service_identity(identity).log_fields()
        )
        stream = io.StringIO()
        handler = logging.getLogger().handlers[0]
        assert isinstance(handler, logging.StreamHandler)
        handler.setStream(stream)
        structlog.contextvars.bind_contextvars(request_id="req-conformance")
        try:
            yield stream
        finally:
            structlog.contextvars.clear_contextvars()


def _lines(stream: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]


def _audit_line(stream: io.StringIO) -> dict[str, Any]:
    trail = RecordAuditTrail(
        InMemoryRecordStore(),
        audit_table("audit"),
        AuditSettings.model_validate({"table_name": "audit", "retention_days": 90, "reason_max_chars": 500}),
    )
    event = AuditEvent(
        actor=ActorReference(kind=ActorKind.USER, issuer="https://idp.test.invalid", subject="user:default/someone"),
        action="webhooks.instance.update",
        target=AuditTarget(kind="webhook_instance", id="instance-1", revision=3),
        outcome=AuditOutcome.REFUSED,
        surface=AuditSurface.API,
        occurred_at=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
        error_code=next(iter(ErrorCode)),
        reason="rotate",
        source_address="192.0.2.10",
    )
    result: OperationResult[None] = asyncio.run(trail.record(event))
    assert result.is_success
    [line] = [line for line in _lines(stream) if line.get("event") == "audit_event"]
    return line


def _security_line(stream: io.StringIO) -> dict[str, Any]:
    listed, unlisted = "1" * 12, "2" * 12
    policy = SnsSenderPolicy(accounts=frozenset({listed}), mode=SnsSenderMode.REPORT_ONLY, max_topic_arn_chars=320)
    report_sns_sender(policy, "Notification", f"arn:aws:sns:ca-central-1:{unlisted}:alerts", "instance-1")
    [line] = [line for line in _lines(stream) if line.get("event") == "webhook_sns_sender_unlisted"]
    return line


def _legacy_line(stream: io.StringIO, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(sentinel, "send_event", lambda payload: True)
    log_to_sentinel("webhook_sent", {"instance_ref": "instance-1", "channel": "C0CONFORM"})
    [line] = [line for line in _lines(stream) if line.get("logger") == "sentinel_legacy"]
    return line


@pytest.fixture
def lines(rendered: io.StringIO, monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, Any]]:
    """One rendered line per table, from its real emitter."""
    return {
        AUDIT: _audit_line(rendered),
        SECURITY: _security_line(rendered),
        LEGACY: _legacy_line(rendered, monkeypatch),
    }


@pytest.mark.parametrize("table", [AUDIT, SECURITY, LEGACY])
def test_each_line_carries_every_field_its_table_maps(lines: dict[str, dict[str, Any]], table: str) -> None:
    """Every column source is on the line, unmasked, and the routing keys select the table."""
    line = lines[table]

    assert not missing_fields(table, line), "\n".join(missing_fields(table, line))
    masked = [field for field in COLUMN_SOURCES[table].values() if line[field] == MASK]
    assert not masked, f"{table}: the redactor masked {masked}"
    assert {key: line[key] for key in ROUTING[table]} == ROUTING[table]


def test_the_security_line_is_not_an_audit_record(lines: dict[str, dict[str, Any]]) -> None:
    """The security-events flow takes every security_audit line except audit_event."""
    assert lines[SECURITY]["event"] != "audit_event"


def test_the_legacy_message_is_a_flat_map_of_strings(lines: dict[str, dict[str, Any]]) -> None:
    """The Message column holds the caller's allowlist of named strings, never a nested record."""
    message = lines[LEGACY]["sentinel_message"]

    assert isinstance(message, dict)
    assert all(isinstance(key, str) and isinstance(value, str) for key, value in message.items())


@pytest.mark.parametrize("table", [AUDIT, LEGACY])
def test_audit_and_legacy_lines_carry_no_field_their_table_would_drop(lines: dict[str, dict[str, Any]], table: str) -> None:
    """A new field needs its Sentinel column first; the security table's Fields column takes the rest."""
    assert not unmapped_fields(table, lines[table]), "\n".join(unmapped_fields(table, lines[table]))


def test_no_mapped_field_name_matches_the_production_redactor(rendered: io.StringIO) -> None:
    """A mapped name the redactor matched would reach Sentinel masked, with the configured extra keys too."""
    names = {field for sources in COLUMN_SOURCES.values() for field in sources.values()} | set(LEGACY_MESSAGE_KEYS)
    extra = frozenset(LoggingSettings().redaction_extra_keys)
    probe = dict.fromkeys(sorted(names), "probe")

    masked = mask_sensitive_data(additional_patterns=extra)(None, "info", dict(probe))

    assert masked == probe


@pytest.mark.parametrize(("table", "field"), [(t, f) for t, sources in COLUMN_SOURCES.items() for f in sources.values()])
def test_a_dropped_field_fails_naming_the_field_and_the_table(lines: dict[str, dict[str, Any]], table: str, field: str) -> None:
    """Removing a mapped field from a real line is reported with the table and the field."""
    line = {key: value for key, value in lines[table].items() if key != field}

    [message] = missing_fields(table, line)

    assert message.startswith(f"{table}.") and repr(field) in message


@pytest.mark.parametrize("table", [AUDIT, LEGACY])
def test_an_added_field_fails_naming_the_field_and_the_table(lines: dict[str, dict[str, Any]], table: str) -> None:
    """A field no column reads is reported with the table that would drop it."""
    line = lines[table] | {"new_field": "value"}

    [message] = unmapped_fields(table, line)

    assert table in message and "'new_field'" in message
