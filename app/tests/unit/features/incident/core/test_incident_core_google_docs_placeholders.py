from unittest.mock import MagicMock, Mock, patch

import pytest
from googleapiclient.errors import HttpError

from contracts.operations import OperationStatus
from contracts.operations.codes import ErrorCode
from features.incident.core.adapters import google_docs


def _http_error(status: int = 403, message: str = "forbidden") -> HttpError:
    resp = Mock()
    resp.status = status
    return HttpError(resp=resp, content=f'{{"error":{{"message":"{message}"}}}}'.encode())


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_replace_placeholders_success(mock_get_docs_service):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.batchUpdate.return_value.execute.return_value = {
        "replies": [{"replaceAllText": {"occurrencesChanged": 2}}]
    }

    result = google_docs.replace_placeholders(
        "document-id",
        {"{{status}}": "Closed", "{{team}}": "Platform"},
        match_case=True,
    )

    assert result is True
    mock_service.documents.return_value.batchUpdate.assert_called_once()
    mock_service.documents.return_value.batchUpdate.return_value.execute.assert_called_once_with()


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_fetch_document_snapshot_success(mock_get_docs_service):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.get.return_value.execute.return_value = {
        "revisionId": "rev-1",
        "body": {"content": [{"paragraph": {"elements": [{"textRun": {"content": "hello"}}]}}]},
    }

    result = google_docs.fetch_document_snapshot("document-id")

    assert result.data == google_docs.DocumentSnapshot(
        content=[{"paragraph": {"elements": [{"textRun": {"content": "hello"}}]}}],
        revision_id="rev-1",
    )
    mock_service.documents.return_value.get.assert_called_once_with(documentId="document-id")


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_fetch_document_snapshot_without_revision_is_unreadable(mock_get_docs_service):
    """A body with no revision cannot guard a later write, so it is not returned as a snapshot."""
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.get.return_value.execute.return_value = {"body": {"content": []}}

    result = google_docs.fetch_document_snapshot("document-id")

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.error_code == ErrorCode.DOCUMENT_UNREADABLE


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_apply_document_edits_success(mock_get_docs_service):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.batchUpdate.return_value.execute.return_value = {"status": "ok"}

    result = google_docs.apply_document_edits("document-id", [{"insertText": {"text": "hello"}}], "rev-1")

    assert result.is_success
    mock_service.documents.return_value.batchUpdate.assert_called_once_with(
        documentId="document-id",
        body={
            "requests": [{"insertText": {"text": "hello"}}],
            "writeControl": {"requiredRevisionId": "rev-1"},
        },
    )
    # The revision guard makes an SDK replay safe, so the write keeps the factory's retry default.
    mock_service.documents.return_value.batchUpdate.return_value.execute.assert_called_once_with()


@pytest.mark.parametrize("message", ["The provided revision ID does not match the current revision ID.", "Invalid index"])
@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_apply_document_edits_reports_any_400_as_a_rejected_edit(mock_get_docs_service, message):
    """Google documents no text for a stale revision, so every 400 is one rejected edit; the caller's re-read tells a lost guard from a bad request."""
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.batchUpdate.return_value.execute.side_effect = _http_error(400, message)

    result = google_docs.apply_document_edits("document-id", [{"insertText": {"text": "hello"}}], "rev-1")
    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == "HTTP_ERROR"


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_apply_document_edits_reports_timeout_as_not_confirmed(mock_get_docs_service):
    """A timed-out write may still land, so it is reported as not applied instead of raising or being resent."""
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    execute = mock_service.documents.return_value.batchUpdate.return_value.execute
    execute.side_effect = TimeoutError("The read operation timed out")

    result = google_docs.apply_document_edits("document-id", [{"insertText": {"text": "hello"}}], "rev-1")
    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.error_code == "TIMEOUT"
    execute.assert_called_once_with()


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_replace_placeholders_degrades_on_classified_http_error(mock_get_docs_service):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.batchUpdate.return_value.execute.side_effect = _http_error(403)

    result = google_docs.replace_placeholders("document-id", {"{{status}}": "Closed"})

    assert result is False


@pytest.mark.parametrize(
    ("raised", "status", "error_code"),
    [
        (_http_error(404), OperationStatus.NOT_FOUND, "404"),
        (_http_error(403), OperationStatus.UNAUTHORIZED, "403"),
        (TimeoutError(), OperationStatus.TRANSIENT_ERROR, ErrorCode.TIMEOUT),
    ],
)
@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_fetch_document_snapshot_classifies_a_failed_read(mock_get_docs_service, raised, status, error_code):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.get.return_value.execute.side_effect = raised

    result = google_docs.fetch_document_snapshot("document-id")

    assert result.status is status
    assert result.error_code == error_code


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_apply_document_edits_degrades_on_classified_http_error(mock_get_docs_service):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.batchUpdate.return_value.execute.side_effect = _http_error(429)

    result = google_docs.apply_document_edits("document-id", [{"insertText": {"text": "hello"}}], "rev-1")

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.error_code == "429"


@patch("features.incident.core.adapters.google_docs.get_docs_service")
def test_adapter_propagates_unmapped_exception(mock_get_docs_service):
    mock_service = MagicMock()
    mock_get_docs_service.return_value = mock_service
    mock_service.documents.return_value.get.return_value.execute.side_effect = RuntimeError("unexpected")

    with pytest.raises(RuntimeError, match="unexpected"):
        google_docs.fetch_document_snapshot("document-id")
