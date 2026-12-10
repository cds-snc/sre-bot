"""``log_to_sentinel`` writes the legacy envelope as one log line beside the Data Collector post.

The platform's subscription filter selects lines on the ``sentinel_legacy`` logger for the
legacy-events table, so the line must carry the event name and the message under
``sentinel_message`` whether or not the post succeeds. ``send_event`` is patched so no
request leaves; the line is read with structlog's ``capture_logs``, and the logger name
through a recording ``get_logger``.
"""

from typing import Any
from unittest.mock import patch

import pytest
from structlog.testing import capture_logs

from integrations.sentinel import client as sentinel


def _legacy_lines(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [line for line in logs if "sentinel_message" in line]


@pytest.mark.parametrize("sent", [True, False])
def test_the_envelope_is_one_info_line_whatever_the_post_outcome(sent: bool) -> None:
    with patch.object(sentinel, "send_event", return_value=sent) as send_event, capture_logs() as logs:
        sentinel.log_to_sentinel("incident_channel_archived", {"incident_id": "inc-1"})

    send_event.assert_called_once_with({"event": "incident_channel_archived", "message": {"incident_id": "inc-1"}})
    [line] = _legacy_lines(logs)
    assert line["event"] == "incident_channel_archived"
    assert line["log_level"] == "info"
    assert line["sentinel_message"] == {"incident_id": "inc-1"}


def test_the_envelope_is_written_when_the_post_raises() -> None:
    with patch.object(sentinel, "send_event", side_effect=RuntimeError("boom")), capture_logs() as logs:
        sentinel.log_to_sentinel("provision_entity_created", {"entity": "e-1"})

    [line] = _legacy_lines(logs)
    assert line["event"] == "provision_entity_created"
    assert line["sentinel_message"] == {"entity": "e-1"}


def test_the_envelope_goes_to_the_sentinel_legacy_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    names: list[str] = []
    real_get_logger = sentinel.structlog.get_logger

    def recording_get_logger(*args: Any) -> Any:
        names.extend(args)
        return real_get_logger(*args)

    monkeypatch.setattr(sentinel.structlog, "get_logger", recording_get_logger)
    with patch.object(sentinel, "send_event", return_value=True):
        sentinel.log_to_sentinel("incident_retro_scheduled", {"incident_id": "inc-1"})

    assert names == [sentinel.SENTINEL_LEGACY_LOGGER]
    assert sentinel.SENTINEL_LEGACY_LOGGER == "sentinel_legacy"


def test_a_classic_payload_is_posted_unchanged_while_the_line_keeps_the_allowlist() -> None:
    """The classic table keeps the content its alert rules read; only the line is minimal."""
    classic = {"event": {"name": "provision_entities", "status": "successful"}, "message": {"entity": {"log_user_name": "u"}}}

    with patch.object(sentinel, "send_event", return_value=True) as send_event, capture_logs() as logs:
        sentinel.log_to_sentinel("provision_entities", {"status": "successful"}, classic_payload=classic)

    send_event.assert_called_once_with(classic)
    [line] = _legacy_lines(logs)
    assert line["event"] == "provision_entities"
    assert line["sentinel_message"] == {"status": "successful"}
