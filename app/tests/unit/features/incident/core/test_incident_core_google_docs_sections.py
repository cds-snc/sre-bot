"""Tests for the Google Docs section reader and draft writer behind GoogleDocsIncidentReport."""

import re
from dataclasses import replace
from unittest.mock import MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from contracts.operations.status import OperationStatus
from features.incident.core.adapters.google_docs import _merge_overlapping, read_document_sections, write_draft_document
from features.incident.core.api import DocumentField, DocumentSection, SectionDraft
from features.incident.postmortem.domain import DEFAULT_REPORT_PROFILE, draft_body
from integrations.google_workspace import client as google_workspace_client

pytestmark = pytest.mark.unit

_CLIENT = "features.incident.core.adapters.google_docs.google_workspace_client"
_RESOURCES = "features.incident.core.adapters.google_docs.get_incident_core_settings"


def _write_draft(document_id, drafts, fields=(), links=None):
    """Write ``drafts`` as section bodies, with the pull requests ``links`` resolves linked, under the template profile."""
    bodies = [draft_body(draft, links or {}) for draft in drafts]
    return write_draft_document(document_id, bodies, fields, DEFAULT_REPORT_PROFILE)


def _utf16_units(text: str) -> int:
    """Length of ``text`` in UTF-16 code units, the unit Google Docs indexes count in."""
    return len(text.encode("utf-16-le")) // 2


def _http_error(status: int) -> HttpError:
    """An ``HttpError`` carrying the status the Drive API would have returned."""

    class FakeResp(dict):
        def __init__(self) -> None:
            super().__init__()
            self.status = status
            self.reason = "boom"

    return HttpError(resp=FakeResp(), content=b"{}")


def _drive_resource_fake(*, copy_response=None, copy_error=None, get_response=None, get_error=None) -> MagicMock:
    """A Drive Resource whose ``files().copy``/``files().get`` return or raise as given."""
    service = MagicMock()
    files = service.files.return_value

    if copy_error is not None:
        files.copy.return_value.execute.side_effect = copy_error
    else:
        files.copy.return_value.execute.return_value = copy_response

    if get_error is not None:
        files.get.return_value.execute.side_effect = get_error
    else:
        files.get.return_value.execute.return_value = get_response

    return service


@pytest.fixture(autouse=True)
def google_client():
    with patch(_CLIENT) as mock_client:
        yield mock_client


@pytest.fixture(autouse=True)
def drive_service(google_client):
    """Serve every Drive call from an in-memory Resource copying "D1" into "NEW1"."""
    service = _drive_resource_fake(
        copy_response={"id": "NEW1"},
        get_response={"name": "testing draft functionality", "parents": ["FOLDER1"]},
    )
    google_client.get_drive_service.return_value = service
    return service


def _copy_request(drive_service: MagicMock):
    """The kwargs of the single ``files().copy`` call made by the run."""
    return drive_service.files.return_value.copy.call_args.kwargs


def _paragraph(text: str, style: str = "NORMAL_TEXT") -> dict:
    return {
        "paragraph": {
            "paragraphStyle": {"namedStyleType": style},
            "elements": [{"textRun": {"content": text}}],
        }
    }


def _document() -> dict:
    """A template-shaped document: preamble, then headings with instructions."""
    return {
        "title": "2026-08-19 checkout outage",
        "body": {
            "content": [
                {"sectionBreak": {}},
                _paragraph("Incident: checkout down\n"),
                _paragraph("Status: In Progress\n"),
                _paragraph("Trigger\n", style="HEADING_2"),
                _paragraph("Describe what caused the incident to begin.\n"),
                _paragraph("Impact\n", style="HEADING_2"),
                _paragraph("Describe who and what was affected.\n"),
            ]
        },
    }


class TestReadSections:
    def test_parses_headings_with_their_instruction_text(self, docs_service):
        docs_service.documents.return_value.get.return_value.execute.return_value = _document()
        sections = read_document_sections("D1", DEFAULT_REPORT_PROFILE).data or []

        assert sections == [
            DocumentSection(heading="Trigger", instructions="Describe what caused the incident to begin.\n"),
            DocumentSection(heading="Impact", instructions="Describe who and what was affected.\n"),
        ]
        assert all(section.has_instructions for section in sections)

    def test_an_unusable_fetch_is_a_transient_failure(self, docs_service):
        docs_service.documents.return_value.get.return_value.execute.return_value = None
        assert read_document_sections("D1", DEFAULT_REPORT_PROFILE).status is OperationStatus.TRANSIENT_ERROR

    @pytest.mark.parametrize("status", [404, 403, 503])
    def test_a_fetch_http_error_is_its_classified_failure(self, docs_service, google_client, status):
        docs_service.documents.return_value.get.return_value.execute.side_effect = _http_error(status)
        google_client.classify_google_error.side_effect = google_workspace_client.classify_google_error
        result = read_document_sections("D1", DEFAULT_REPORT_PROFILE)

        assert result.status is google_workspace_client.classify_google_error(_http_error(status))[0]

        google_client.get_docs_service.assert_called_once()


def _report_with_timeline() -> dict:
    """An incident report shaped like the real template's timeline section."""
    content = [
        {"sectionBreak": {}},
        _paragraph("Status: In Progress\n"),
        _paragraph("Detailed Timeline\n", style="HEADING_2"),
        _paragraph("⚠️ SRE Bot Automatically Generated Timeline ⚠️\n"),
        _paragraph("This timeline is automatically generated by the SRE Bot by reacting with 💾…\n"),
        _paragraph("DO NOT REMOVE this line as the SRE bot needs it as a placeholder.\n"),
        _paragraph(" ➡️ 14:09 Bob: rolled back deploy\n"),
        _paragraph("Trigger\n", style="HEADING_2"),
        _paragraph("Describe the trigger.\n"),
    ]
    # Give every element a plausible index range.
    cursor = 1
    for element in content:
        length = len(_paragraph_text_of(element)) or 1
        element["startIndex"] = cursor
        element["endIndex"] = cursor + length
        cursor += length
    return {"title": "2026-08-19 checkout outage", "body": {"content": content}}


def _paragraph_text_of(element: dict) -> str:
    paragraph = element.get("paragraph")
    if not paragraph:
        return ""
    return "".join(e.get("textRun", {}).get("content", "") for e in paragraph.get("elements", []))


def _indexed(elements: list[dict]) -> dict:
    """Give paragraphs plausible index ranges, as the Docs API does."""
    cursor = 1
    for element in elements:
        length = len(_paragraph_text_of(element)) or 1
        element["startIndex"] = cursor
        element["endIndex"] = cursor + length
        cursor += length
    return {"title": "testing draft functionality", "body": {"content": elements}}


def _template_document() -> dict:
    """A copy of the real incident template: headings over italic guidance."""
    return _indexed(
        [
            _paragraph("testing draft functionality\n"),
            _paragraph("Name: testing draft functionality\n"),
            _paragraph("On-call:\n"),
            _paragraph("Author(s):\n"),
            _paragraph("Detection time:\n"),
            _paragraph("Status: In Progress\n"),
            _paragraph("Impact\n", style="HEADING_1"),
            _paragraph("End-users:\n"),
            _paragraph("CDS Staff:\n"),
            _paragraph("Summary\n", style="HEADING_1"),
            _italic("Summarize the incident in a few sentences.\n"),
            _paragraph("Detailed Timeline\n", style="HEADING_1"),
            _italic("Provide a detailed incident timeline.\n"),
            _paragraph("Five whys and Root Cause(s)\n", style="HEADING_1"),
            _italic("Ask yourself why 5 times.\n"),
            _paragraph("Lessons Learned\n", style="HEADING_1"),
            _italic("What did we learn from this incident?\n"),
            _paragraph("Action Items:\n", style="HEADING_1"),
            _italic("What should we do now to prevent a future incident?\n"),
        ]
    )


def _docs_resource_fake(*, get_response=None, get_error=None, batch_response=None, batch_error=None) -> MagicMock:
    """A Docs Resource whose ``documents().get`` and ``batchUpdate`` are deterministic."""
    service = MagicMock()
    documents = service.documents.return_value

    if get_error is not None:
        documents.get.return_value.execute.side_effect = get_error
    else:
        documents.get.return_value.execute.return_value = get_response

    if batch_error is not None:
        documents.batchUpdate.return_value.execute.side_effect = batch_error
    else:
        documents.batchUpdate.return_value.execute.return_value = batch_response

    return service


@pytest.fixture(autouse=True)
def docs_service(google_client):
    service = _docs_resource_fake(get_response=_template_document(), batch_response={})
    google_client.get_docs_service.return_value = service
    return service


def _batch_requests(docs_service: MagicMock, index: int = 0):
    """Return the request body from one Docs batch update call."""
    calls = docs_service.documents.return_value.batchUpdate.call_args_list
    return calls[index].kwargs["body"]["requests"] if calls else []


def _write(docs_service, drafts, *, fields=()):
    """Run write_draft_document against a copied template and return requests."""
    docs_service.documents.return_value.get.return_value.execute.return_value = _template_document()
    docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
    written = _write_draft("D1", drafts, fields)
    # The first batch is the content fill; a second, cosmetic batch shrinks the
    # metadata labels afterwards.
    return written, _batch_requests(docs_service)


def _inserted_text(requests) -> str:
    return "".join(r["insertText"]["text"] for r in requests if "insertText" in r)


def _style_of(requests, text: str):
    """Return (paragraph_styles, text_styles) covering the line holding ``text``."""
    insert = next(r["insertText"] for r in requests if r.get("insertText", {}).get("text", "").strip() == text)
    index = insert["location"]["index"]
    paragraph = [
        r["updateParagraphStyle"]
        for r in requests
        if r.get("updateParagraphStyle", {}).get("range", {}).get("startIndex") == index
    ]
    text_styles = [
        r["updateTextStyle"] for r in requests if r.get("updateTextStyle", {}).get("range", {}).get("startIndex") == index
    ]
    return paragraph, text_styles


class TestWriteDraftDocument:
    """The draft is a filled-in copy of the report, preserving its format."""

    @pytest.mark.parametrize("status", [404, 403, 503])
    def test_draft_fetch_http_error_returns_none(self, docs_service, google_client, status):
        docs_service.documents.return_value.get.return_value.execute.side_effect = _http_error(status)
        google_client.classify_google_error.side_effect = google_workspace_client.classify_google_error
        drafts = [SectionDraft(heading="Summary", content="x", is_drafted=True)]
        assert _write_draft("D1", drafts) is None

    @pytest.mark.parametrize("status", [404, 403, 503])
    def test_populate_http_error_returns_none(self, docs_service, google_client, status):
        docs_service.documents.return_value.batchUpdate.return_value.execute.side_effect = _http_error(status)
        google_client.classify_google_error.side_effect = google_workspace_client.classify_google_error
        drafts = [SectionDraft(heading="Summary", content="x", is_drafted=True)]
        assert _write_draft("D1", drafts) is None

    def test_copies_the_source_report_rather_than_building_a_blank_doc(self, drive_service, docs_service):
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        written, _ = _write(docs_service, drafts)

        assert written is not None
        assert written.document_id == "NEW1"
        assert written.created is True
        # Copied from the source so the template's tables, metadata block and
        # guidance survive; never created as an empty document.
        request = _copy_request(drive_service)
        assert request["body"]["name"].startswith("testing draft functionality - AI draft ")
        assert request["body"]["parents"][0] == "FOLDER1"
        assert request["fileId"] == "D1"
        assert request["fields"] == "id"
        assert request["supportsAllDrives"] is True

    def test_copy_source_document_disables_retries(self, drive_service, docs_service):
        """File copy is not naturally idempotent; retries risk duplicate drafts."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        _write(docs_service, drafts)

        drive_service.files.return_value.copy.return_value.execute.assert_called_once_with(num_retries=0)

    def test_populate_batch_update_disables_retries(self, drive_service, docs_service):
        """Batch update with index-based requests corrupts the draft on replay."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        _write(docs_service, drafts)

        docs_service.documents.return_value.batchUpdate.return_value.execute.assert_called_once_with(num_retries=0)

    def test_template_read_executes_with_default_retries(self, drive_service, docs_service):
        """Template fetch is a read; retries apply to handle transient errors."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        _write(docs_service, drafts)

        docs_service.documents.return_value.get.return_value.execute.assert_called_with()

    def test_drive_copy_failure_writes_nothing(self, drive_service, docs_service):
        """A copy that never happened leaves no document to fill."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        with patch(_CLIENT) as mock_client:
            mock_client.get_drive_service.return_value = _drive_resource_fake(
                copy_error=_http_error(503),
                get_response={"name": "testing draft functionality", "parents": ["FOLDER1"]},
            )
            mock_client.classify_google_error.return_value = (OperationStatus.TRANSIENT_ERROR, "503", None)
            written = _write_draft("D1", drafts)

        assert written is None
        docs_service.documents.return_value.batchUpdate.assert_not_called()

    def test_metadata_failure_still_copies_into_the_configured_folder(self, google_client):
        """An unreadable source still yields a draft responders can find."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        with patch(_RESOURCES) as mock_resources:
            service = _drive_resource_fake(copy_response={"id": "NEW1"}, get_error=_http_error(404))
            google_client.get_drive_service.return_value = service
            google_client.classify_google_error.return_value = (OperationStatus.NOT_FOUND, "404", None)
            mock_resources.return_value.folder_id = "FALLBACK_FOLDER"
            written = _write_draft("D1", drafts)

        assert written is not None
        assert _copy_request(service)["body"]["parents"] == ["FALLBACK_FOLDER"]

    def test_guidance_is_kept_and_content_goes_below_it(self, docs_service):
        """The template's italic guidance stays; the draft lands under it."""
        document = _template_document()
        guidance = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Summarize the incident"))
        next_heading = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Detailed Timeline"))
        drafts = [
            SectionDraft(heading="Summary", content="Checkout was down for 40 minutes.", is_drafted=True),
            SectionDraft(heading="Action Items:", content="Guidance text", is_drafted=False),
        ]

        _, requests = _write(docs_service, drafts)

        # Nothing in the template is removed on a first run.
        assert not any("deleteContentRange" in r for r in requests)
        insert = next(
            r["insertText"]
            for r in requests
            if "insertText" in r and r["insertText"]["text"].startswith("Checkout was down for 40 minutes.")
        )
        # Below the guidance, at the end of the section.
        assert insert["location"]["index"] > guidance["endIndex"] - 1
        assert insert["location"]["index"] == next_heading["startIndex"]

    def test_generated_content_is_marked_with_a_named_range(self, docs_service):
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        _, requests = _write(docs_service, drafts)

        created = [r["createNamedRange"] for r in requests if "createNamedRange" in r]
        assert len(created) == 1
        assert created[0]["name"] == "incident_draft::Summary"
        span = created[0]["range"]
        assert span["endIndex"] > span["startIndex"]

    def test_unanswered_sections_are_left_completely_untouched(self, docs_service):
        """They keep the template's own guidance — no rewriting needed."""
        drafts = [SectionDraft(heading="Summary", content="Template guidance", is_drafted=False)]

        written, _ = _write(docs_service, drafts)

        assert written is None
        docs_service.documents.return_value.batchUpdate.assert_not_called()

    def test_sections_are_rewritten_bottom_up(self, docs_service):
        """A higher edit must never invalidate indices already used below it."""
        drafts = [
            SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True),
            SectionDraft(heading="Lessons Learned", content="Add a canary.", is_drafted=True, as_list=True),
        ]

        _, requests = _write(docs_service, drafts)

        deletes = [r["deleteContentRange"]["range"]["startIndex"] for r in requests if "deleteContentRange" in r]
        assert deletes == sorted(deletes, reverse=True)

    def test_banner_is_inserted_last_so_it_cannot_shift_other_edits(self, docs_service):
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        _, requests = _write(docs_service, drafts)

        inserts = [r["insertText"] for r in requests if "insertText" in r]
        assert inserts[-1]["location"]["index"] == 1
        assert inserts[-1]["text"].startswith("AI draft · generated ")

    def test_every_run_starts_from_a_fresh_copy(self, drive_service, docs_service):
        """A pristine document cannot inherit the previous run's output."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        written, requests = _write(docs_service, drafts)

        assert written is not None
        assert written.document_id == "NEW1"
        assert written.created is True
        drive_service.files.return_value.copy.assert_called_once()
        # Nothing to sweep on a clean copy, so nothing is deleted.
        assert not any("deleteContentRange" in r for r in requests)

    def test_each_run_gets_its_own_name(self, drive_service, docs_service):
        """Otherwise the folder fills with identically titled documents."""
        drafts = [SectionDraft(heading="Summary", content="x", is_drafted=True)]

        _write(docs_service, drafts)

        name = _copy_request(drive_service)["body"]["name"]
        assert re.fullmatch(r"testing draft functionality - AI draft \d{4}-\d{2}-\d{2} \d{2}:\d{2}", name)

    def test_source_document_is_never_written_to(self, docs_service):
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        _write(docs_service, drafts)

        written_ids = {call.kwargs["documentId"] for call in docs_service.documents.return_value.batchUpdate.call_args_list}
        assert written_ids == {"NEW1"}


class TestSectionFormatting:
    """Formatting rules applied when filling a section body."""

    def _requests_for(self, docs_service, heading: str, content: str, *, as_list: bool = False):
        drafts = [SectionDraft(heading=heading, content=content, is_drafted=True, as_list=as_list)]
        _, requests = _write(docs_service, drafts)
        return requests

    def test_retrospective_labels_become_subheadings_with_bullets(self, docs_service):
        content = "What went wrong:\n- The canary step was skipped\nWhat went well:\n- Rollback was quick\n"

        requests = self._requests_for(docs_service, "Lessons Learned", content, as_list=True)

        paragraph, _ = _style_of(requests, "What went wrong")
        assert paragraph[0]["paragraphStyle"]["namedStyleType"] == "HEADING_3"
        assert len([r for r in requests if "createParagraphBullets" in r]) == 2

    def test_action_items_bullet_even_when_unmarked(self, docs_service):
        requests = self._requests_for(docs_service, "Action Items:", "Add a canary step\nAlert on failures", as_list=True)

        assert len([r for r in requests if "createParagraphBullets" in r]) == 2

    def test_stray_markdown_is_stripped(self, docs_service):
        requests = self._requests_for(docs_service, "Summary", "A **bad** deploy.")

        assert "A bad deploy." in _inserted_text(requests)
        assert "**" not in _inserted_text(requests)


class TestMetadataFields:
    """The report's `Label: value` header block, filled in the draft copy."""

    def test_fills_a_field_value_after_its_colon(self, docs_service):
        document = _template_document()
        detection = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Detection time:"))
        fields = [DocumentField(label="Detection time", value="2026-08-17 10:46")]

        _, requests = _write(docs_service, [], fields=fields)

        insert = next(
            r["insertText"] for r in requests if "insertText" in r and r["insertText"]["text"].strip() == "2026-08-17 10:46"
        )
        # Lands immediately after "Detection time:" and before the newline.
        assert insert["location"]["index"] == detection["startIndex"] + len("Detection time:")
        assert insert["location"]["index"] < detection["endIndex"]

    def test_fields_are_written_even_with_no_answered_sections(self, docs_service):
        fields = [DocumentField(label="Author(s)", value="Sylvia, Pat, Guillaume")]

        written, requests = _write(docs_service, [], fields=fields)

        assert written is not None
        assert "Sylvia, Pat, Guillaume" in _inserted_text(requests)

    def test_empty_values_and_unknown_labels_are_skipped(self, docs_service):
        fields = [
            DocumentField(label="Detection time", value="   "),
            DocumentField(label="Nonexistent Field", value="x"),
        ]

        written, _ = _write(docs_service, [], fields=fields)

        assert written is None
        docs_service.documents.return_value.batchUpdate.assert_not_called()

    def test_only_the_preamble_is_scanned_for_fields(self, docs_service):
        """A colon inside a section body is prose, not a metadata field."""
        document = _template_document()
        document["body"]["content"].append(_paragraph("Note: this is prose in a section\n"))
        fields = [DocumentField(label="Note", value="should not be written")]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        written = _write_draft("D1", [], fields)

        assert written is None


class TestRegularTextLabels:
    """Metadata labels render as ordinary body text, not headings."""

    def _styling_requests(self, docs_service):
        _write(docs_service, [SectionDraft(heading="Summary", content="x", is_drafted=True)])
        return _batch_requests(docs_service)

    def test_labels_become_body_text_not_headings(self, docs_service):
        requests = self._styling_requests(docs_service)

        # The batch also carries content styling now, so match the label
        # restyling by its own field mask.
        text_styles = [r["updateTextStyle"] for r in requests if r.get("updateTextStyle", {}).get("fields") == "bold,fontSize"]
        label_starts = {t["range"]["startIndex"] for t in text_styles}
        paragraph_styles = [
            r["updateParagraphStyle"]
            for r in requests
            if r.get("updateParagraphStyle", {}).get("range", {}).get("startIndex") in label_starts
        ]

        # Five labels in the fixture: On-call, Author(s), Detection time
        # (preamble) plus End-users and CDS Staff (inside Impact).
        assert len(text_styles) == 5
        assert len(paragraph_styles) == 5

        assert all(p["paragraphStyle"]["namedStyleType"] == "NORMAL_TEXT" for p in paragraph_styles)
        # Bold and an enlarged font both make a label loom; reset both.
        assert all(t["textStyle"]["bold"] is False for t in text_styles)
        assert all(t["textStyle"]["fontSize"]["magnitude"] == 11 for t in text_styles)

    def test_labels_are_matched_wherever_they_appear(self, docs_service):
        """End-users/CDS Staff live inside Impact, not the preamble block."""
        document = _template_document()
        impact_label = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("End-users:"))

        requests = self._styling_requests(docs_service)

        starts = [r["updateTextStyle"]["range"]["startIndex"] for r in requests if "updateTextStyle" in r]
        assert impact_label["startIndex"] in starts

    def test_non_metadata_lines_are_left_alone(self, docs_service):
        requests = self._styling_requests(docs_service)

        document = _template_document()
        status = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Status:"))
        name = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Name:"))
        starts = [r["updateTextStyle"]["range"]["startIndex"] for r in requests if "updateTextStyle" in r]
        assert status["startIndex"] not in starts
        assert name["startIndex"] not in starts

    def test_styling_failure_does_not_fail_the_draft(self, docs_service):
        """The pass is cosmetic; a draft that exists beats one that errored."""
        docs_service.documents.return_value.get.return_value.execute.return_value = _template_document()
        docs_service.documents.return_value.batchUpdate.return_value.execute.side_effect = [{}, None]
        written = _write_draft("D1", [SectionDraft(heading="Summary", content="x", is_drafted=True)])

        assert written is not None
        assert written.document_id == "NEW1"


class TestBannerAccumulation:
    """A pile of banners from earlier runs must be cleared, not trimmed by one."""

    def _document_with_banners(self, count: int) -> dict:
        banners = [
            _paragraph(f"AI draft · generated 2026-08-2{i} 17:44 UTC · review every section before sharing\n")
            for i in range(count)
        ]
        return _indexed(
            [
                *banners,
                _paragraph("testing draft functionality\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                _paragraph("Summarize the incident.\n"),
            ]
        )

    def _run_against(self, docs_service, document):
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return _batch_requests(docs_service)

    def test_every_stale_banner_is_deleted(self, docs_service):
        document = self._document_with_banners(3)
        banner_spans = [
            (e["startIndex"], e["endIndex"])
            for e in document["body"]["content"]
            if _paragraph_text_of(e).startswith("AI draft · generated")
        ]

        requests = self._run_against(docs_service, document)

        deletes = {
            (r["deleteContentRange"]["range"]["startIndex"], r["deleteContentRange"]["range"]["endIndex"])
            for r in requests
            if "deleteContentRange" in r
        }
        assert set(banner_spans) <= deletes
        # Exactly one banner is written back.
        assert _inserted_text(requests).count("AI draft · generated") == 1

    def test_banner_deletes_run_highest_index_first(self, docs_service):
        """Otherwise each deletion shifts the ones still to come."""
        requests = self._run_against(docs_service, self._document_with_banners(3))

        banner_deletes = [
            r["deleteContentRange"]["range"]["startIndex"]
            for r in requests
            if "deleteContentRange" in r and r["deleteContentRange"]["range"]["startIndex"] < 250
        ]
        assert banner_deletes == sorted(banner_deletes, reverse=True)

    def test_a_document_with_no_banner_gets_exactly_one(self, docs_service):
        requests = self._run_against(docs_service, self._document_with_banners(0))

        assert _inserted_text(requests).count("AI draft · generated") == 1


class TestInlineLabelValues:
    """Impact's labelled groups are filled beside their label, not below it."""

    def _impact_template(self) -> dict:
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Impact\n", style="HEADING_1"),
                _paragraph("Include impact to all potential different groups.\n"),
                _paragraph("End-users:\n"),
                _paragraph("CDS Staff:\n"),
                _paragraph("Other government department(s):\n"),
                _paragraph("Other:\n"),
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                _italic("Provide a detailed timeline.\n"),
            ]
        )

    def _run(self, docs_service, content: str):
        drafts = [SectionDraft(heading="Impact", content=content, is_drafted=True)]
        document = self._impact_template()
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return document, _batch_requests(docs_service)

    _CONTENT = (
        "End-users: Vulnerability reports were not generated.\n"
        "CDS Staff: Three engineers investigated.\n"
        "Other government department(s): No impact was stated.\n"
        "Other: No financial impact was stated.\n"
    )

    def test_values_land_on_their_label_line(self, docs_service):
        document, requests = self._run(docs_service, self._CONTENT)
        labels = {_paragraph_text_of(e).partition(":")[0]: e for e in document["body"]["content"] if ":" in _paragraph_text_of(e)}

        placed = {r["insertText"]["text"].strip(): r["insertText"]["location"]["index"] for r in requests if "insertText" in r}
        end_users = labels["End-users"]
        # Immediately after "End-users:" and before that paragraph's newline.
        assert placed["Vulnerability reports were not generated."] == end_users["startIndex"] + len("End-users:")
        assert placed["Vulnerability reports were not generated."] < end_users["endIndex"]

    def test_labels_are_not_repeated_in_the_output(self, docs_service):
        _, requests = self._run(docs_service, self._CONTENT)

        inserted = _inserted_text(requests)
        assert "End-users:" not in inserted
        assert "CDS Staff:" not in inserted
        # The values themselves are written.
        assert "Three engineers investigated." in inserted

    def test_each_label_gets_its_own_named_range(self, docs_service):
        _, requests = self._run(docs_service, self._CONTENT)

        names = {r["createNamedRange"]["name"] for r in requests if "createNamedRange" in r}
        assert names == {
            "incident_draft::Impact::end-users",
            "incident_draft::Impact::cds staff",
            "incident_draft::Impact::other government department(s)",
            "incident_draft::Impact::other",
        }

    def test_unlabelled_prose_still_goes_below_the_guidance(self, docs_service):
        _, requests = self._run(docs_service, "The failure went unnoticed for about five weeks.\n")

        inserted = _inserted_text(requests)
        assert "The failure went unnoticed for about five weeks." in inserted
        names = {r["createNamedRange"]["name"] for r in requests if "createNamedRange" in r}
        assert names == {"incident_draft::Impact"}

    def test_guidance_sentences_with_colons_are_not_treated_as_labels(self, docs_service):
        """A long lead-in is prose, not a label to fill."""
        _, requests = self._run(docs_service, "Include impact to all potential different groups: none stated.\n")

        names = {r["createNamedRange"]["name"] for r in requests if "createNamedRange" in r}
        assert names == {"incident_draft::Impact"}


class TestEmptyImpactLabels:
    """Labels nothing filled are dropped rather than left as bare stubs."""

    def _impact_document(self) -> dict:
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Impact\n", style="HEADING_1"),
                _paragraph("Include impact to all potential different groups.\n"),
                _paragraph("End-users:\n"),
                _paragraph("CDS Staff:\n"),
                _paragraph("Other government department(s):\n"),
                _paragraph("Other:\n"),
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                _paragraph("Provide a timeline.\n"),
            ]
        )

    def _run(self, docs_service, drafts, document=None):
        document = document or self._impact_document()
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return document, _batch_requests(docs_service)

    @staticmethod
    def _deleted(requests, element) -> bool:
        return any(
            r["deleteContentRange"]["range"]["startIndex"] <= element["startIndex"]
            and r["deleteContentRange"]["range"]["endIndex"] >= element["endIndex"]
            for r in requests
            if "deleteContentRange" in r
        )

    def test_unfilled_labels_are_removed_and_filled_ones_kept(self, docs_service):
        drafts = [
            SectionDraft(
                heading="Impact",
                content="End-users: Reports were not generated.\nCDS Staff: Three engineers investigated.\n",
                is_drafted=True,
            )
        ]

        document, requests = self._run(docs_service, drafts)
        by_label = {
            _paragraph_text_of(e).partition(":")[0]: e for e in document["body"]["content"] if ":" in _paragraph_text_of(e)
        }

        assert not self._deleted(requests, by_label["End-users"])
        assert not self._deleted(requests, by_label["CDS Staff"])
        assert self._deleted(requests, by_label["Other government department(s)"])
        assert self._deleted(requests, by_label["Other"])

    def test_an_undrafted_section_keeps_its_template_labels(self, docs_service):
        """Nothing was written there, so the structure stays for a human."""
        drafts = [SectionDraft(heading="Impact", content="Guidance", is_drafted=False)]

        document, requests = self._run(docs_service, drafts)

        assert requests == []

    def test_a_label_holding_an_earlier_value_is_not_removed(self, docs_service):
        document = self._impact_document()
        existing = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Other:"))
        existing["paragraph"]["elements"][0]["textRun"]["content"] = "Other: A value from a previous run\n"
        drafts = [SectionDraft(heading="Impact", content="End-users: Reports were not generated.\n", is_drafted=True)]

        document, requests = self._run(docs_service, drafts, document)

        assert not self._deleted(requests, existing)


class TestPullRequestHyperlinks:
    """ "PR 1898" in the written text becomes a link when a URL is known."""

    _LINKS = {"1898": "https://github.com/cds-snc/sre-bot/pull/1898"}

    def _run(self, docs_service, content: str, links=...):
        links = self._LINKS if links is ... else links
        drafts = [SectionDraft(heading="Summary", content=content, is_drafted=True)]
        docs_service.documents.return_value.get.return_value.execute.return_value = _template_document()
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts, (), links)
        return _batch_requests(docs_service)

    @staticmethod
    def _links_in(requests):
        return [r["updateTextStyle"] for r in requests if r.get("updateTextStyle", {}).get("fields") == "link"]

    @staticmethod
    def _insert_of(requests, fragment):
        return next(r["insertText"] for r in requests if "insertText" in r and fragment in r["insertText"]["text"])

    def test_reference_is_linked_over_exactly_its_own_text(self, docs_service):
        requests = self._run(docs_service, "Guillaume opened PR 1898 to add try/except.")

        linked = self._links_in(requests)
        assert len(linked) == 1
        assert linked[0]["textStyle"]["link"]["url"] == self._LINKS["1898"]

        insert = self._insert_of(requests, "PR 1898")
        text, base = insert["text"], insert["location"]["index"]
        span = linked[0]["range"]
        assert text[span["startIndex"] - base : span["endIndex"] - base] == "PR 1898"

    def test_link_range_counts_utf16_code_units_after_an_emoji(self, docs_service):
        """Docs indexes are UTF-16 code units, so an emoji before the reference moves the link by two."""
        requests = self._run(docs_service, "\U0001f525 Guillaume opened PR 1898.")

        (linked,) = self._links_in(requests)
        insert = self._insert_of(requests, "PR 1898")
        text, base = insert["text"], insert["location"]["index"]
        offset = _utf16_units(text[: text.index("PR 1898")])
        assert linked["range"] == {"startIndex": base + offset, "endIndex": base + offset + len("PR 1898")}

    def test_text_after_an_emoji_line_is_inserted_past_its_utf16_length(self, docs_service):
        """The running insert index advances by UTF-16 code units, so later inserts and styles do not drift."""
        requests = self._run(docs_service, "\U0001f525 Checkout was down.\nRolled back the deploy.", links={})

        first = self._insert_of(requests, "Checkout was down")
        second = self._insert_of(requests, "Rolled back")
        start = first["location"]["index"]
        end = start + _utf16_units(first["text"])
        assert second["location"]["index"] == end
        styled = [
            r["updateParagraphStyle"]["range"]
            for r in requests
            if r.get("updateParagraphStyle", {}).get("range", {}).get("startIndex") == start
        ]
        assert styled == [{"startIndex": start, "endIndex": end}]

    def test_hash_and_case_variants_are_recognised(self, docs_service):
        requests = self._run(docs_service, "See pr #1898 for the fix.")

        assert len(self._links_in(requests)) == 1

    def test_unknown_numbers_are_left_as_plain_text(self, docs_service):
        """The repository cannot be inferred, and a wrong link beats no link."""
        requests = self._run(docs_service, "PR 4242 was mentioned but never linked.")

        assert self._links_in(requests) == []

    def test_no_links_map_means_no_link_requests(self, docs_service):
        requests = self._run(docs_service, "Guillaume opened PR 1898.", links={})

        assert self._links_in(requests) == []


def _italic(text: str) -> dict:
    """A guidance paragraph, as the template renders it."""
    return {
        "paragraph": {
            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
            "elements": [{"textRun": {"content": text, "textStyle": {"italic": True}}}],
        }
    }


class TestEnsuredGuidance:
    """Detailed Timeline and Trigger always carry their guidance."""

    _TIMELINE_TEXT = "Provide a detailed incident timeline, in chronological order"
    _TRIGGER_TEXT = "Was there a clear trigger to the incident/outage?"

    def _document(self, *, with_guidance: bool) -> dict:
        trigger_body = (
            [_italic("Was there a clear trigger to the incident/outage? If not, leave it blank.\n")] if with_guidance else []
        )
        timeline_body = (
            [_italic("Provide a detailed incident timeline, in chronological order, timestamp…\n")]
            if with_guidance
            else [_paragraph("DO NOT REMOVE this line as the SRE bot needs it as a placeholder.\n")]
        )
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                *timeline_body,
                _paragraph("Trigger\n", style="HEADING_1"),
                *trigger_body,
                _paragraph("Detection\n", style="HEADING_1"),
                _italic("How and when did CDS detect the incident?\n"),
            ]
        )

    def _run(self, docs_service, document, drafts):
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return _batch_requests(docs_service)

    def test_missing_guidance_is_restored_under_both_headings(self, docs_service):
        document = self._document(with_guidance=False)
        drafts = [SectionDraft(heading="Trigger", content="A config removal.", is_drafted=True)]

        requests = self._run(docs_service, document, drafts)

        inserted = _inserted_text(requests)
        assert self._TIMELINE_TEXT in inserted
        assert self._TRIGGER_TEXT in inserted

    def test_restored_guidance_is_muted_italic_like_the_template(self, docs_service):
        document = self._document(with_guidance=False)

        requests = self._run(docs_service, document, [SectionDraft(heading="Trigger", content="x", is_drafted=True)])

        insert = next(r["insertText"] for r in requests if "insertText" in r and self._TRIGGER_TEXT in r["insertText"]["text"])
        style = next(
            r["updateTextStyle"]
            for r in requests
            if r.get("updateTextStyle", {}).get("range", {}).get("startIndex") == insert["location"]["index"]
        )
        assert style["textStyle"]["italic"] is True
        assert "foregroundColor" in style["textStyle"]

    def test_guidance_lands_directly_under_its_heading(self, docs_service):
        document = self._document(with_guidance=False)
        heading = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Trigger"))

        requests = self._run(docs_service, document, [SectionDraft(heading="Trigger", content="x", is_drafted=True)])

        insert = next(r["insertText"] for r in requests if "insertText" in r and self._TRIGGER_TEXT in r["insertText"]["text"])
        assert insert["location"]["index"] == heading["endIndex"]

    def test_existing_guidance_is_not_duplicated(self, docs_service):
        document = self._document(with_guidance=True)

        requests = self._run(docs_service, document, [SectionDraft(heading="Trigger", content="x", is_drafted=True)])

        inserted = _inserted_text(requests)
        assert self._TRIGGER_TEXT not in inserted
        assert self._TIMELINE_TEXT not in inserted

    def test_drafted_trigger_keeps_its_guidance(self, docs_service):
        """It is no longer removed once answered."""
        document = self._document(with_guidance=True)
        guidance = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Was there"))

        requests = self._run(
            docs_service, document, [SectionDraft(heading="Trigger", content="A config removal.", is_drafted=True)]
        )

        assert not any(
            r["deleteContentRange"]["range"]["startIndex"] <= guidance["startIndex"]
            and r["deleteContentRange"]["range"]["endIndex"] >= guidance["endIndex"]
            for r in requests
            if "deleteContentRange" in r
        )


class TestPreFilledMetadataIsNotDuplicated:
    """Values set at incident creation are authoritative and left alone."""

    def _document(self) -> dict:
        return _indexed(
            [
                _paragraph("Impact\n", style="HEADING_1"),
                _italic("Include impact to all potential different groups.\n"),
                # Filled when the incident was created.
                _paragraph("Name: testing draft functionality\n"),
                _paragraph("Team: Site reliability engineering\n"),
                _paragraph("Status: In Progress\n"),
                # Left blank by the template.
                _paragraph("End-users:\n"),
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                _italic("Provide a timeline.\n"),
            ]
        )

    def _run(self, docs_service, content: str):
        document = self._document()
        drafts = [SectionDraft(heading="Impact", content=content, is_drafted=True)]
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return document, _batch_requests(docs_service)

    def test_a_label_that_already_has_a_value_is_not_written_beside(self, docs_service):
        """The reported bug: "Status: In Progress In Progress"."""
        _, requests = self._run(docs_service, "Status: In Progress\nName: testing draft functionality\n")

        inserts = [r["insertText"]["text"] for r in requests if "insertText" in r]
        assert not any("In Progress" in text for text in inserts)
        assert not any("testing draft functionality" in text for text in inserts)

    def test_blank_labels_are_still_filled(self, docs_service):
        document, requests = self._run(docs_service, "End-users: Reports were not generated.\nStatus: In Progress\n")
        end_users = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("End-users:"))

        insert = next(
            r["insertText"] for r in requests if "insertText" in r and "Reports were not generated." in r["insertText"]["text"]
        )
        assert insert["location"]["index"] == end_users["startIndex"] + len("End-users:")

    def test_a_value_this_package_wrote_before_is_replaced_not_appended(self, docs_service):
        # Built with the earlier value in place so the indices match the text.
        document = _indexed(
            [
                _paragraph("Impact\n", style="HEADING_1"),
                _italic("Include impact to all potential different groups.\n"),
                _paragraph("End-users: An earlier value\n"),
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                _italic("Provide a timeline.\n"),
            ]
        )
        end_users = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("End-users:"))
        value_start = end_users["startIndex"] + len("End-users:")
        document["namedRanges"] = {
            "incident_draft::Impact::end-users": {
                "namedRanges": [
                    {"namedRangeId": "r1", "ranges": [{"startIndex": value_start, "endIndex": end_users["endIndex"] - 1}]}
                ]
            }
        }
        drafts = [SectionDraft(heading="Impact", content="End-users: A newer value.\n", is_drafted=True)]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)

        requests = _batch_requests(docs_service)
        deletes = [r["deleteContentRange"]["range"] for r in requests if "deleteContentRange" in r]
        assert {"startIndex": value_start, "endIndex": end_users["endIndex"] - 1} in deletes
        assert "A newer value." in _inserted_text(requests)


def _grey(text: str) -> dict:
    """Guidance styled with colour rather than italics."""
    return {
        "paragraph": {
            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
            "elements": [
                {
                    "textRun": {
                        "content": text,
                        "textStyle": {"foregroundColor": {"color": {"rgbColor": {"red": 0.6, "green": 0.6, "blue": 0.6}}}},
                    }
                }
            ],
        }
    }


class TestStaleSectionContentSweep:
    """A section holds the template plus one generation — not two summaries."""

    def _document(self, guidance=None) -> dict:
        guidance = guidance or _italic("Summarize the incident in a few sentences.\n")
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                guidance,
                # An earlier run's paragraph, unmarked.
                _paragraph("The vulnerability report had been failing for a couple of weeks.\n"),
                _paragraph("Impact\n", style="HEADING_1"),
                _italic("Include impact to all groups.\n"),
                _paragraph("End-users:\n"),
                _paragraph("CDS Staff:\n"),
            ]
        )

    def _run(self, docs_service, document):
        drafts = [SectionDraft(heading="Summary", content="A newer, tighter summary.", is_drafted=True)]
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return _batch_requests(docs_service)

    @staticmethod
    def _deleted(requests, element) -> bool:
        return any(
            r["deleteContentRange"]["range"]["startIndex"] <= element["startIndex"]
            and r["deleteContentRange"]["range"]["endIndex"] >= element["endIndex"]
            for r in requests
            if "deleteContentRange" in r
        )

    def _find(self, document, prefix):
        return next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith(prefix))

    def test_the_earlier_runs_paragraph_is_swept(self, docs_service):
        document = self._document()
        requests = self._run(docs_service, document)

        assert self._deleted(requests, self._find(document, "The vulnerability report had been failing"))
        assert "A newer, tighter summary." in _inserted_text(requests)

    def test_italic_guidance_survives(self, docs_service):
        document = self._document()
        requests = self._run(docs_service, document)

        assert not self._deleted(requests, self._find(document, "Summarize the incident"))

    def test_grey_guidance_survives_even_without_italics(self, docs_service):
        """Deleting a template's instructions would be a destructive misread."""
        document = self._document(guidance=_grey("Summarize the incident in a few sentences.\n"))
        requests = self._run(docs_service, document)

        assert not self._deleted(requests, self._find(document, "Summarize the incident"))

    def test_other_sections_and_their_labels_are_untouched(self, docs_service):
        document = self._document()
        requests = self._run(docs_service, document)

        for prefix in ("Include impact to all groups", "End-users:", "CDS Staff:"):
            assert not self._deleted(requests, self._find(document, prefix))


class TestLabelHeadingsAreNotSections:
    """A heading reading "Name: ..." is a labelled value, not a section."""

    def _document(self) -> dict:
        """Labels the template styles as headings, as the real one does."""
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Name: testing draft functionality\n", style="HEADING_2"),
                _paragraph("Team: Site reliability engineering\n", style="HEADING_2"),
                _paragraph("Status: In Progress\n", style="HEADING_2"),
                _paragraph("Impact\n", style="HEADING_1"),
                _italic("Include impact to all groups.\n"),
                _paragraph("End-users:\n"),
                _paragraph("Other government department(s):\n", style="HEADING_2"),
                _paragraph("Other:\n", style="HEADING_2"),
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize the incident.\n"),
            ]
        )

    def test_labelled_headings_are_not_offered_as_sections(self, docs_service):
        docs_service.documents.return_value.get.return_value.execute.return_value = self._document()
        sections = read_document_sections("D1", DEFAULT_REPORT_PROFILE).data or []

        headings = [s.heading for s in sections]
        assert headings == ["Impact", "Summary"]
        for label in ("Name: testing draft functionality", "Other:", "Other government department(s):"):
            assert label not in headings

    def test_a_label_the_profile_only_drops_when_empty_is_not_a_section(self, docs_service):
        """A profile may list a label to drop when empty without restyling it; styled as a heading, it is still a label.

        The default profile's drop-when-empty labels are all restyled too, so a profile is built
        here with "Audience" in the drop-when-empty set alone.
        """
        profile = replace(
            DEFAULT_REPORT_PROFILE,
            remove_when_empty_labels=DEFAULT_REPORT_PROFILE.remove_when_empty_labels | {"audience"},
        )
        document = _indexed(
            [
                _paragraph("Impact\n", style="HEADING_1"),
                _italic("Include impact to all groups.\n"),
                _paragraph("Audience:\n", style="HEADING_2"),
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize the incident.\n"),
            ]
        )
        docs_service.documents.return_value.get.return_value.execute.return_value = document

        headings = [s.heading for s in read_document_sections("D1", profile).data or []]

        assert headings == ["Impact", "Summary"]

    def test_impact_labels_styled_as_headings_are_filled_inline(self, docs_service):
        """They belong to Impact, so each value lands beside its own label."""
        document = self._document()
        drafts = [
            SectionDraft(
                heading="Impact",
                content=(
                    "End-users: Reports were not generated.\n"
                    "Other government department(s): No impact.\n"
                    "Other: No financial impact.\n"
                ),
                is_drafted=True,
            )
        ]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)

        requests = _batch_requests(docs_service)
        placed = {r["insertText"]["text"].strip(): r["insertText"]["location"]["index"] for r in requests if "insertText" in r}
        for label, value in (
            ("End-users:", "Reports were not generated."),
            ("Other government department(s):", "No impact."),
            ("Other:", "No financial impact."),
        ):
            element = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith(label))
            assert placed[value] == element["startIndex"] + len(label)

    def test_labels_styled_as_headings_are_restyled_to_body_text(self, docs_service):
        """Otherwise "Other:" looms over "End-users:" beside it."""
        docs_service.documents.return_value.get.return_value.execute.return_value = self._document()
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", [SectionDraft(heading="Summary", content="x", is_drafted=True)])

        styling = _batch_requests(docs_service)
        styles = [r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"] for r in styling if "updateParagraphStyle" in r]
        assert styles and all(style == "NORMAL_TEXT" for style in styles)


class TestMetadataBlockBelowLabelHeadings:
    """The metadata block sits under headings the template styles as labels."""

    def _document(self) -> dict:
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                # Styled as headings by the template — the scan must not stop here.
                _paragraph("Name: testing draft functionality\n", style="HEADING_2"),
                _paragraph("Team: Site reliability engineering\n", style="HEADING_2"),
                _paragraph("On-call:\n"),
                _paragraph("Author(s):\n"),
                _paragraph("Detection time:\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize the incident.\n"),
            ]
        )

    def test_fields_below_a_label_heading_are_still_found(self, docs_service):
        document = self._document()
        fields = [
            DocumentField(label="Author(s)", value="SRE Bot (AI generated)"),
            DocumentField(label="Detection time", value="2026-08-17 10:46"),
        ]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", [], (), {})
        requests = _batch_requests(docs_service)
        assert requests == []  # nothing to write without fields

        docs_service.documents.return_value.batchUpdate.reset_mock()
        docs_service.documents.return_value.get.return_value.execute.return_value = self._document()
        _write_draft("D1", [], fields, {})

        requests = _batch_requests(docs_service)
        inserted = _inserted_text(requests)
        assert "SRE Bot (AI generated)" in inserted
        assert "2026-08-17 10:46" in inserted

    def test_the_scan_still_stops_at_a_real_section(self, docs_service):
        """A colon inside a section body is prose, not a metadata field."""
        document = _indexed(
            [
                _paragraph("On-call:\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                _paragraph("Note: this is prose inside a section\n"),
            ]
        )

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        written = _write_draft("D1", [], [DocumentField(label="Note", value="should not be written")], {})

        assert written is None


class TestDoubledValueRepair:
    """`Status: In Progress In Progress` is collapsed back to one value."""

    def _document(self, *lines: str) -> dict:
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                *[_paragraph(line) for line in lines],
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize the incident.\n"),
            ]
        )

    def _run(self, docs_service, document):
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        # A real run always carries at least one drafted section.
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        _write_draft("D1", drafts, (), {})
        return _batch_requests(docs_service)

    def test_a_doubled_value_is_collapsed(self, docs_service):
        document = self._document("Status: In Progress In Progress\n")
        status = next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith("Status:"))

        requests = self._run(docs_service, document)

        value_start = status["startIndex"] + len("Status") + 1
        assert {"deleteContentRange": {"range": {"startIndex": value_start, "endIndex": status["endIndex"] - 1}}} in requests
        insert = next(
            r["insertText"] for r in requests if "insertText" in r and r["insertText"]["location"]["index"] == value_start
        )
        assert insert["text"] == " In Progress"

    def test_every_doubled_metadata_line_is_repaired(self, docs_service):
        document = self._document(
            "Name: testing draft functionality testing draft functionality\n",
            "Team: Site reliability engineering Site reliability engineering\n",
            "Date: 2026-08-17 2026-08-17\n",
        )

        requests = self._run(docs_service, document)

        inserted = [r["insertText"]["text"] for r in requests if "insertText" in r]
        assert " testing draft functionality" in inserted
        assert " Site reliability engineering" in inserted
        assert " 2026-08-17" in inserted

    def test_a_doubled_url_is_repaired(self, docs_service):
        url = "https://gcdigital.slack.com/archives/C0BRP3Z7WQ0"
        document = self._document(f"Slack channel: {url} {url}\n")

        requests = self._run(docs_service, document)

        inserted = [r["insertText"]["text"] for r in requests if "insertText" in r]
        assert f" {url}" in inserted

    def test_a_single_value_is_left_alone(self, docs_service):
        document = self._document("Status: In Progress\n", "Name: testing draft functionality\n")

        assert not any("deleteContentRange" in r for r in self._run(docs_service, document))

    def test_a_value_that_merely_repeats_a_word_is_left_alone(self, docs_service):
        """Only an exact doubling is collapsed; prose is not second-guessed."""
        document = self._document("Other: The report failed and the report was fixed\n")

        assert not any("deleteContentRange" in r for r in self._run(docs_service, document))

    def test_repairs_are_ordered_bottom_up_with_everything_else(self, docs_service):
        document = self._document(
            "Name: testing draft functionality testing draft functionality\n",
            "Status: In Progress In Progress\n",
        )

        requests = self._run(docs_service, document)

        positions = [r["deleteContentRange"]["range"]["startIndex"] for r in requests if "deleteContentRange" in r]
        assert positions == sorted(positions, reverse=True)


class TestEditsNeverOverlap:
    """Overlapping deletions shred neighbouring text into fragments."""

    def _accumulated_draft(self) -> dict:
        """A draft carrying history from several earlier versions."""
        return _indexed(
            [
                _paragraph("AI draft · generated 2026-08-20 23:13 UTC · review\n"),
                _paragraph("Name: testing draft functionality testing draft functionality\n"),
                _paragraph("Status: In Progress In Progress\n"),
                _paragraph("Lessons Learned\n", style="HEADING_1"),
                _italic("What did we learn?\n"),
                _paragraph("What went well\n"),
                _paragraph("Rollback was quick\n"),
                _paragraph("What went wrong\n"),
                _paragraph("Old stale paragraph from an earlier run\n"),
                _paragraph("What went well\n", style="HEADING_3"),
                _paragraph("Another stale line\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize the incident.\n"),
                _paragraph("An earlier summary paragraph\n"),
            ]
        )

    def _requests(self, docs_service):
        drafts = [
            SectionDraft(heading="Lessons Learned", content="What went wrong:\n- New point\n", is_drafted=True, as_list=True),
            SectionDraft(heading="Summary", content="A new summary.", is_drafted=True),
        ]
        docs_service.documents.return_value.get.return_value.execute.return_value = self._accumulated_draft()
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts, (), {})
        return _batch_requests(docs_service)

    def test_no_two_deletions_overlap(self, docs_service):
        requests = self._requests(docs_service)
        deletes = [
            (r["deleteContentRange"]["range"]["startIndex"], r["deleteContentRange"]["range"]["endIndex"])
            for r in requests
            if "deleteContentRange" in r
        ]

        overlapping = [
            (first, second)
            for i, first in enumerate(deletes)
            for second in deletes[i + 1 :]
            if first[0] < second[1] and second[0] < first[1]
        ]
        assert overlapping == [], f"overlapping deletions corrupt the document: {overlapping}"

    def test_no_insert_lands_inside_a_deleted_range(self, docs_service):
        requests = self._requests(docs_service)
        deletes = [
            (r["deleteContentRange"]["range"]["startIndex"], r["deleteContentRange"]["range"]["endIndex"])
            for r in requests
            if "deleteContentRange" in r
        ]
        inserts = [r["insertText"]["location"]["index"] for r in requests if "insertText" in r]

        swallowed = [(d, i) for d in deletes for i in inserts if d[0] < i < d[1]]
        assert swallowed == [], f"these inserts would be deleted again: {swallowed}"

    def test_merging_joins_overlapping_and_touching_spans(self):
        assert _merge_overlapping([(271, 305), (286, 305)]) == [(271, 305)]
        assert _merge_overlapping([(10, 20), (20, 30)]) == [(10, 30)]
        assert _merge_overlapping([(10, 20), (25, 30)]) == [(10, 20), (25, 30)]
        assert _merge_overlapping([(10, 10), (12, 11)]) == []


def _bullet(text: str = "") -> dict:
    """A list item, as the template seeds each section with."""
    return {
        "paragraph": {
            "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
            "bullet": {"listId": "l1"},
            "elements": [{"textRun": {"content": f"{text}\n"}}],
        }
    }


class TestTemplateNoiseRemoved:
    """Scaffolding the template seeds is cleared once a section is drafted."""

    def _document(self) -> dict:
        return _indexed(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize the incident in a few sentences.\n"),
                _paragraph("\n"),  # the template's trailing blank
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                _paragraph("DO NOT REMOVE this line as the SRE bot needs it as a placeholder.\n"),
                _paragraph("Trigger\n", style="HEADING_1"),
                _italic("Was there a clear trigger?\n"),
                _bullet(),
                _paragraph("Lessons Learned\n", style="HEADING_1"),
                _italic("What did we learn?\n"),
                _paragraph("What went well\n"),
                _bullet(),
            ]
        )

    def _run(self, docs_service, drafts):
        document = self._document()
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return document, _batch_requests(docs_service)

    @staticmethod
    def _deleted(requests, element) -> bool:
        return any(
            r["deleteContentRange"]["range"]["startIndex"] <= element["startIndex"]
            and r["deleteContentRange"]["range"]["endIndex"] >= element["endIndex"]
            for r in requests
            if "deleteContentRange" in r
        )

    def _find(self, document, prefix):
        return next(e for e in document["body"]["content"] if _paragraph_text_of(e).startswith(prefix))

    def test_the_timeline_marker_is_removed_from_the_draft(self, docs_service):
        """It exists so the report can be appended to; a draft has no use for it."""
        document, requests = self._run(docs_service, [SectionDraft(heading="Summary", content="x", is_drafted=True)])

        assert self._deleted(requests, self._find(document, "DO NOT REMOVE"))

    def test_empty_template_bullets_are_removed_from_a_drafted_section(self, docs_service):
        document, requests = self._run(
            docs_service, [SectionDraft(heading="Trigger", content="A config removal.", is_drafted=True)]
        )
        empty_bullet = document["body"]["content"][8]

        assert self._deleted(requests, empty_bullet)

    def test_content_lands_directly_under_the_guidance(self, docs_service):
        """Not below the template's trailing blank, which showed as a gap."""
        document, requests = self._run(
            docs_service, [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]
        )
        guidance = self._find(document, "Summarize the incident")

        insert = next(
            r["insertText"] for r in requests if "insertText" in r and r["insertText"]["text"].startswith("Checkout was down.")
        )
        assert insert["location"]["index"] == guidance["endIndex"]

    def test_an_undrafted_sections_bullets_are_left_alone(self, docs_service):
        """Nothing filled it, so its scaffolding is still the useful content."""
        document, requests = self._run(docs_service, [SectionDraft(heading="Summary", content="x", is_drafted=True)])
        trigger_bullet = document["body"]["content"][8]

        assert not self._deleted(requests, trigger_bullet)


def _table(rows: list[list[str]]) -> dict:
    """A Docs table whose cells carry plausible index ranges."""
    return {"table": {"tableRows": [{"tableCells": [{"content": [], "_text": c} for c in row]} for row in rows]}}


def _indexed_with_table(elements: list[dict], table_rows: list[list[str]]) -> dict:
    """Build a document ending in a table, indexing paragraphs and cells alike."""
    cursor = 1
    for element in elements:
        length = len(_paragraph_text_of(element)) or 1
        element["startIndex"], element["endIndex"] = cursor, cursor + length
        cursor += length

    rows = []
    table_start = cursor
    for row in table_rows:
        cells = []
        for cell_text in row:
            length = len(cell_text) + 1
            cells.append(
                {
                    "content": [
                        {
                            "startIndex": cursor,
                            "endIndex": cursor + length,
                            "paragraph": {
                                "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                                "elements": [{"textRun": {"content": f"{cell_text}\n"}}],
                            },
                        }
                    ]
                }
            )
            cursor += length
        rows.append({"tableCells": cells})
    table = {"startIndex": table_start, "endIndex": cursor, "table": {"tableRows": rows}}
    return {"title": "testing draft functionality", "body": {"content": [*elements, table]}}


class TestActionItemsTable:
    """Action items land in the template's table, where owners get assigned."""

    def _document(self, extra_rows: int = 3) -> dict:
        return _indexed_with_table(
            [
                _paragraph("testing draft functionality\n"),
                _paragraph("Action Items:\n", style="HEADING_1"),
                _italic("What should we do now to prevent a future incident?\n"),
            ],
            [
                ["Action Item", "Type", "Owner", "Issue #", "Priority", "Done"],
                *[["", "", "", "", "", ""] for _ in range(extra_rows)],
            ],
        )

    def _run(self, docs_service, content: str, extra_rows: int = 3):
        document = self._document(extra_rows)
        drafts = [SectionDraft(heading="Action Items:", content=content, is_drafted=True, as_list=True)]
        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)
        return document, _batch_requests(docs_service)

    @staticmethod
    def _cell_index(document, row: int) -> int:
        table = document["body"]["content"][-1]["table"]
        return table["tableRows"][row]["tableCells"][0]["content"][0]["startIndex"]

    def test_items_are_written_into_successive_rows(self, docs_service):
        content = "- Add a canary deploy step\n- Alert on the 500 rate\n"

        document, requests = self._run(docs_service, content)

        placed = {r["insertText"]["text"].strip(): r["insertText"]["location"]["index"] for r in requests if "insertText" in r}
        assert placed["Add a canary deploy step"] == self._cell_index(document, 1)
        assert placed["Alert on the 500 rate"] == self._cell_index(document, 2)

    def test_the_header_row_is_never_written_over(self, docs_service):
        document, requests = self._run(docs_service, "- Add a canary deploy step\n")

        header_index = self._cell_index(document, 0)
        assert all(r["insertText"]["location"]["index"] != header_index for r in requests if "insertText" in r)

    def test_items_beyond_the_available_rows_stay_as_bullets(self, docs_service):
        """Filling only what fits would silently drop the rest."""
        content = "- First\n- Second\n- Third\n"

        _, requests = self._run(docs_service, content, extra_rows=1)

        inserted = _inserted_text(requests)
        assert "First" in inserted
        assert "Second" in inserted and "Third" in inserted
        # The overflow keeps its bullets rather than vanishing.
        assert any("createParagraphBullets" in r for r in requests)

    def test_items_are_not_written_both_to_the_table_and_as_bullets(self, docs_service):
        _, requests = self._run(docs_service, "- Add a canary deploy step\n")

        inserted = _inserted_text(requests)
        assert inserted.count("Add a canary deploy step") == 1

    def test_a_row_someone_already_filled_is_left_alone(self, docs_service):
        document = _indexed_with_table(
            [
                _paragraph("Action Items:\n", style="HEADING_1"),
                _italic("What should we do now?\n"),
            ],
            [
                ["Action Item", "Type", "Owner", "Issue #", "Priority", "Done"],
                ["Existing item somebody wrote", "Repair", "Ada", "", "P1", ""],
                ["", "", "", "", "", ""],
            ],
        )
        drafts = [SectionDraft(heading="Action Items:", content="- A new item\n", is_drafted=True, as_list=True)]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)

        requests = _batch_requests(docs_service)
        table = document["body"]["content"][-1]["table"]
        filled_index = table["tableRows"][1]["tableCells"][0]["content"][0]["startIndex"]
        empty_index = table["tableRows"][2]["tableCells"][0]["content"][0]["startIndex"]

        placed = [r["insertText"]["location"]["index"] for r in requests if "insertText" in r]
        assert filled_index not in placed
        assert empty_index in placed

    def test_a_section_without_a_table_still_writes_bullets(self, docs_service):
        document = _indexed(
            [
                _paragraph("Lessons Learned\n", style="HEADING_1"),
                _italic("What did we learn?\n"),
                _paragraph("Summary\n", style="HEADING_1"),
                _italic("Summarize.\n"),
            ]
        )
        drafts = [SectionDraft(heading="Lessons Learned", content="- A point\n", is_drafted=True, as_list=True)]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)

        requests = _batch_requests(docs_service)
        assert "A point" in _inserted_text(requests)


class TestRoundTripCount:
    """Network round trips dominate the run; each one removed is real time."""

    def test_writing_a_draft_makes_the_minimum_calls(self, drive_service, docs_service):
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        _write(docs_service, drafts)

        # One metadata lookup for name and folder together, one copy.
        files = drive_service.files.return_value
        assert files.get.call_count == 1
        assert files.copy.call_count == 1
        # The source is never fetched just to read its title.
        assert docs_service.documents.return_value.get.call_count == 1
        # Content and label styling share a single batch.
        assert docs_service.documents.return_value.batchUpdate.call_count == 1

    def test_label_styling_leads_the_batch(self, docs_service):
        """It changes no lengths, so it is valid against the same snapshot."""
        drafts = [SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True)]

        _, requests = _write(docs_service, drafts)

        first_edit = next(i for i, r in enumerate(requests) if "insertText" in r or "deleteContentRange" in r)
        styling = [i for i, r in enumerate(requests) if r.get("updateTextStyle", {}).get("fields") == "bold,fontSize"]
        assert styling and max(styling) < first_edit


class TestReportIsReadOnly:
    """The incident report is never written to — only ever read."""

    def test_no_write_ever_targets_the_source_document(self, drive_service, docs_service):
        drafts = [
            SectionDraft(heading="Summary", content="Checkout was down.", is_drafted=True),
            SectionDraft(
                heading="Detailed Timeline",
                content="- 14:02 Ada: alert fired\n",
                is_drafted=True,
                as_list=True,
            ),
        ]

        _write(docs_service, drafts)

        written_ids = {call.kwargs["documentId"] for call in docs_service.documents.return_value.batchUpdate.call_args_list}
        assert written_ids == {"NEW1"}, "the report id must never be written to"
        # The source is touched only through read-only calls: Drive metadata to
        # name and place the copy, and the copy itself for the fill.
        metadata_request = drive_service.files.return_value.get.call_args.kwargs
        assert metadata_request["fileId"] == "D1"
        assert metadata_request["fields"] == "id, name, parents"
        assert "D1" not in {call.kwargs["documentId"] for call in docs_service.documents.return_value.get.call_args_list}

    def test_the_timeline_is_drafted_into_the_copy_like_any_other_section(self, docs_service):
        document = _indexed(
            [
                _paragraph("Detailed Timeline\n", style="HEADING_1"),
                _italic("Provide a detailed incident timeline.\n"),
                _paragraph("Trigger\n", style="HEADING_1"),
                _italic("Was there a clear trigger?\n"),
            ]
        )
        drafts = [
            SectionDraft(
                heading="Detailed Timeline",
                content="- 14:02 Ada: alert fired\n- 14:20 Ada: recovered\n",
                is_drafted=True,
                as_list=True,
            )
        ]

        docs_service.documents.return_value.get.return_value.execute.return_value = document
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts)

        call = docs_service.documents.return_value.batchUpdate.call_args_list[0]
        document_id = call.kwargs["documentId"]
        requests = call.kwargs["body"]["requests"]
        assert document_id == "NEW1"
        assert "14:02 Ada: alert fired" in _inserted_text(requests)


class TestEveryPullRequestFormIsLinked:
    """Whatever wording the model uses, the reader gets a clickable link."""

    _LINKS = {
        "1898": "https://github.com/cds-snc/sre-bot/pull/1898",
        "2001": "https://github.com/cds-snc/sre-bot/pull/2001",
    }

    def _linked_urls(self, docs_service, content: str) -> list[str]:
        drafts = [SectionDraft(heading="Summary", content=content, is_drafted=True)]
        docs_service.documents.return_value.get.return_value.execute.return_value = _template_document()
        docs_service.documents.return_value.batchUpdate.return_value.execute.return_value = {}
        _write_draft("D1", drafts, (), self._LINKS)
        requests = _batch_requests(docs_service)
        return [
            r["updateTextStyle"]["textStyle"]["link"]["url"]
            for r in requests
            if r.get("updateTextStyle", {}).get("fields") == "link"
        ]

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param("Reverted by PR 1898.", id="pr_number"),
            pytest.param("Reverted by PR #1898.", id="pr_hash"),
            pytest.param("Reverted by PRs 1898.", id="plural"),
            pytest.param("Reverted by pull request 1898.", id="spelled_out"),
            pytest.param("Reverted by #1898.", id="bare_hash"),
        ],
    )
    def test_each_wording_becomes_a_link(self, docs_service, content):
        assert self._linked_urls(docs_service, content) == ["https://github.com/cds-snc/sre-bot/pull/1898"]

    def test_a_url_written_into_the_text_links_to_itself(self, docs_service):
        """The model may copy the URL through; it must still be clickable."""
        urls = self._linked_urls(docs_service, "Reverted by https://github.com/cds-snc/other/pull/77.")

        assert urls == ["https://github.com/cds-snc/other/pull/77"]

    def test_several_references_in_one_line_are_each_linked(self, docs_service):
        urls = self._linked_urls(docs_service, "PR 1898 broke it and PR 2001 fixed it.")

        assert urls == [
            "https://github.com/cds-snc/sre-bot/pull/1898",
            "https://github.com/cds-snc/sre-bot/pull/2001",
        ]

    def test_an_unresolved_reference_stays_plain_text(self, docs_service):
        """A wrong link is worse than none."""
        assert self._linked_urls(docs_service, "Reverted by PR 4242.") == []
