"""Tests for turning drafted section text into neutral blocks and for the default report profile."""

import pytest

from features.incident.core.api import (
    BulletBlock,
    HeadingBlock,
    ParagraphBlock,
    SectionDraft,
    TextRun,
)
from features.incident.postmortem.domain import (
    DEFAULT_REPORT_PROFILE,
    draft_body,
    render_blocks,
    single_value_if_doubled,
)

pytestmark = pytest.mark.unit

_PR_URL = "https://github.com/cds-snc/sre-bot/pull/1898"


def _texts(blocks) -> list[tuple[str, str]]:
    """The block kind name and text of each block."""
    return [(type(block).__name__, block.text) for block in blocks]


class TestRenderBlocks:
    """Model text becomes headings, bullets and paragraphs."""

    def test_unbulleted_lines_are_paragraphs(self):
        assert _texts(render_blocks("Checkout was down.\nWe rolled back.")) == [
            ("ParagraphBlock", "Checkout was down."),
            ("ParagraphBlock", "We rolled back."),
        ]

    @pytest.mark.parametrize("marker", ["-", "*", "•"])
    def test_a_marker_opens_a_bullet_with_the_marker_removed(self, marker):
        assert _texts(render_blocks(f"{marker} Rolled back the deploy")) == [("BulletBlock", "Rolled back the deploy")]

    def test_a_short_line_ending_in_a_colon_is_a_heading_without_its_colon(self):
        assert _texts(render_blocks("What went wrong:\n- The canary step was skipped")) == [
            ("HeadingBlock", "What went wrong"),
            ("BulletBlock", "The canary step was skipped"),
        ]

    def test_a_long_sentence_ending_in_a_colon_stays_a_paragraph(self):
        sentence = "This sentence has far too many words to be a label:"

        assert _texts(render_blocks(sentence)) == [("ParagraphBlock", sentence)]

    def test_forced_bullets_bullet_every_unmarked_line_but_not_headings(self):
        assert _texts(render_blocks("Add a canary step\nWhat went well:\nAlert on failures", force_bullets=True)) == [
            ("BulletBlock", "Add a canary step"),
            ("HeadingBlock", "What went well"),
            ("BulletBlock", "Alert on failures"),
        ]

    def test_blank_lines_are_dropped(self):
        assert _texts(render_blocks("One\n\n   \nTwo")) == [("ParagraphBlock", "One"), ("ParagraphBlock", "Two")]

    def test_empty_content_is_one_blank_paragraph(self):
        assert _texts(render_blocks("  \n ")) == [("ParagraphBlock", "")]

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("A **bad** deploy.", "A bad deploy."),
            ("A __bad__ deploy.", "A bad deploy."),
            ("## Summary heading", "Summary heading"),
            ("- **Bold** bullet", "Bold bullet"),
        ],
    )
    def test_markdown_emphasis_and_heading_markers_are_removed(self, raw, expected):
        assert render_blocks(raw)[0].text == expected


class TestPullRequestLinks:
    """A reference to a pull request becomes a run carrying the URL."""

    _LINKS = {"1898": _PR_URL}

    def test_a_reference_becomes_a_link_run_over_exactly_its_text(self):
        (block,) = render_blocks("Guillaume opened PR 1898 to add try/except.", links=self._LINKS)

        assert block.runs == (
            TextRun("Guillaume opened "),
            TextRun("PR 1898", _PR_URL),
            TextRun(" to add try/except."),
        )

    @pytest.mark.parametrize("wording", ["PR 1898", "PR #1898", "PRs 1898", "pull request 1898", "pr #1898", "#1898"])
    def test_every_wording_of_a_known_number_is_linked(self, wording):
        (block,) = render_blocks(f"Reverted by {wording}.", links=self._LINKS)

        assert [run for run in block.runs if run.url] == [TextRun(wording, _PR_URL)]

    def test_a_url_written_into_the_text_links_to_itself(self):
        (block,) = render_blocks("Reverted by https://github.com/cds-snc/other/pull/77.")

        assert [run for run in block.runs if run.url] == [
            TextRun("https://github.com/cds-snc/other/pull/77", "https://github.com/cds-snc/other/pull/77")
        ]

    def test_an_unresolved_number_stays_plain_text(self):
        (block,) = render_blocks("PR 4242 was mentioned.", links=self._LINKS)

        assert block.runs == (TextRun("PR 4242 was mentioned."),)

    def test_several_references_are_each_linked_in_order(self):
        links = {**self._LINKS, "2001": "https://github.com/cds-snc/sre-bot/pull/2001"}

        (block,) = render_blocks("PR 1898 broke it and PR 2001 fixed it.", links=links)

        assert [run.url for run in block.runs if run.url] == [links["1898"], links["2001"]]

    def test_links_survive_in_headings_and_bullets(self):
        blocks = render_blocks("See PR 1898:\n- Fixed by #1898", links=self._LINKS)

        assert isinstance(blocks[0], HeadingBlock)
        assert isinstance(blocks[1], BulletBlock)
        assert all(any(run.url for run in block.runs) for block in blocks)


class TestDraftBody:
    """A section draft becomes a body that keeps its flags."""

    def test_the_heading_and_flags_carry_over(self):
        draft = SectionDraft(heading="Action Items", content="- Add a canary", is_drafted=True, as_list=True)

        body = draft_body(draft, {})

        assert (body.heading, body.is_drafted, body.as_list) == ("Action Items", True, True)
        assert body.blocks == (BulletBlock((TextRun("Add a canary"),)),)

    def test_a_list_section_bullets_unmarked_lines(self):
        draft = SectionDraft(heading="Action Items", content="Add a canary step", is_drafted=True, as_list=True)

        assert isinstance(draft_body(draft, {}).blocks[0], BulletBlock)

    def test_an_unanswered_section_keeps_its_guidance_as_blocks(self):
        draft = SectionDraft(heading="Trigger", content="Describe the trigger.", is_drafted=False)

        body = draft_body(draft, {})

        assert body.is_drafted is False
        assert body.blocks == (ParagraphBlock((TextRun("Describe the trigger."),)),)


class TestSingleValueIfDoubled:
    """A value written twice collapses back to one; anything else is left alone."""

    @pytest.mark.parametrize(
        ("value", "single"),
        [
            (" In Progress In Progress", "In Progress"),
            (" 2026-08-17 2026-08-17", "2026-08-17"),
            ("abab", "ab"),
            (" https://x.example/a https://x.example/a\n", "https://x.example/a"),
        ],
    )
    def test_an_exact_doubling_is_halved(self, value, single):
        assert single_value_if_doubled(value) == single

    @pytest.mark.parametrize("value", ["", "   ", "In Progress", "The report failed and the report was fixed", "abc"])
    def test_anything_else_is_left_alone(self, value):
        assert single_value_if_doubled(value) is None


class TestDefaultReportProfile:
    """The default profile names the template's labels, guidance and draft wording."""

    def test_impact_groups_are_removed_when_empty(self):
        assert DEFAULT_REPORT_PROFILE.remove_when_empty_labels == frozenset(
            {"end-users", "cds staff", "other government department(s)", "other"}
        )

    def test_metadata_labels_that_loom_as_headings_become_regular_text(self):
        assert {"detection time", "on-call", "author(s)", "facilitators"} <= DEFAULT_REPORT_PROFILE.regular_text_labels
        assert DEFAULT_REPORT_PROFILE.remove_when_empty_labels <= DEFAULT_REPORT_PROFILE.regular_text_labels

    def test_labelled_values_the_template_styles_as_headings(self):
        assert DEFAULT_REPORT_PROFILE.metadata_labels == frozenset({"name", "team", "date", "slack channel", "status"})

    def test_guidance_is_ensured_under_the_timeline_and_trigger(self):
        assert set(DEFAULT_REPORT_PROFILE.ensured_guidance) == {"detailedtimeline", "trigger"}
        assert DEFAULT_REPORT_PROFILE.ensured_guidance["trigger"].startswith("Was there a clear trigger")

    def test_the_draft_title_and_banner_wording(self):
        assert DEFAULT_REPORT_PROFILE.title_suffix == " - AI draft"
        assert DEFAULT_REPORT_PROFILE.banner_prefix == "AI draft · generated"
        assert DEFAULT_REPORT_PROFILE.banner_suffix == " · review every section before sharing"

    def test_the_profile_collapses_a_doubled_value(self):
        assert DEFAULT_REPORT_PROFILE.collapse_repeated_value("ab ab") == "ab"
