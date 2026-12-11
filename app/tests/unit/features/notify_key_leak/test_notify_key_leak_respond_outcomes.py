"""Unit tests for the response to one leak report: each outcome, retries and the recorded steps.

The revoker and the announcer are Protocol fakes; the step log is in memory, as the inbox item
keeps it. Assertions cover the result the inbox acts on, what was announced and how often the
vendor was called.
"""

import pytest
from structlog.testing import capture_logs

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.workplace import WorkplaceSystem
from features.notify_key_leak.domain import Conversation, Revocation
from features.notify_key_leak.service import KeyLeakResponse
from tests.unit.features.notify_key_leak.conftest import (
    KEY,
    LOCATION,
    SECRET,
    SERVICE_ID,
    Announcer,
    Languages,
    Revoker,
    Steps,
    Translator,
    context,
    message,
)

pytestmark = pytest.mark.unit

CONVERSATION = Conversation(WorkplaceSystem.SLACK, "T1", "C1")
TRANSIENT: OperationResult[Revocation] = OperationResult.transient_error("busy", ErrorCode.SERVER_ERROR, retry_after=30)
REFUSED: OperationResult[Revocation] = OperationResult.error(
    OperationStatus.UNAUTHORIZED, "refused", error_code=ErrorCode.UNAUTHENTICATED
)


def _response(revoker: Revoker, announcer: Announcer, conversation: Conversation | None = CONVERSATION) -> KeyLeakResponse:
    return KeyLeakResponse(
        revoker=revoker,
        announcer=announcer,
        conversation=conversation,
        languages=Languages(),
        translator=Translator(),
        max_value_chars=200,
    )


def _titles(announcer: Announcer) -> list[str]:
    return [announcement.title.parts[0][1].split(":")[0] for announcement in announcer.sent]


@pytest.mark.parametrize("revocation", list(Revocation))
async def test_a_confirmed_outcome_is_announced_once_with_its_facts_in_every_language(revocation: Revocation) -> None:
    revoker, announcer, steps = Revoker([OperationResult.success(data=revocation)]), Announcer(), Steps()

    result = await _response(revoker, announcer).respond(message(), context(steps))

    assert result.is_success
    assert [report.token for report in revoker.reports] == [KEY]
    (announcement,) = announcer.sent
    assert _titles(announcer) == [f"notify_key_leak.{revocation}.title"]
    assert [language for language, _ in announcement.body.parts] == ["en-US", "fr-FR"]
    for _, body in announcement.body.parts:
        for fact in ("my_test-key", SERVICE_ID, LOCATION):
            assert fact in body
    assert steps.recorded == {revocation.value, f"announced.{revocation}"}


async def test_a_failed_announcement_is_retried_and_never_revokes_again() -> None:
    revoker, steps = Revoker(), Steps()
    announcer = Announcer([OperationResult.transient_error("slack down", retry_after=9)])

    first = await _response(revoker, announcer).respond(message(), context(steps))
    second = await _response(revoker, announcer).respond(message(), context(steps))

    assert (first.status, first.retry_after) == (OperationStatus.TRANSIENT_ERROR, 9)
    assert second.is_success
    assert len(revoker.reports) == 1 and len(announcer.sent) == 2


async def test_an_announced_outcome_is_not_announced_again() -> None:
    revoker, announcer = Revoker(), Announcer()
    steps = Steps({"revoked", "announced.revoked"})

    result = await _response(revoker, announcer).respond(message(), context(steps))

    assert result.is_success
    assert revoker.reports == [] and announcer.sent == []


async def test_a_transient_failure_is_announced_once_and_retried_until_it_is_revoked() -> None:
    revoker, announcer, steps = Revoker([TRANSIENT, TRANSIENT]), Announcer(), Steps()
    response = _response(revoker, announcer)

    results = [await response.respond(message(), context(steps)) for _ in range(3)]

    assert [(result.status, result.retry_after) for result in results[:2]] == [(OperationStatus.TRANSIENT_ERROR, 30)] * 2
    assert results[2].is_success
    assert _titles(announcer) == ["notify_key_leak.retrying.title", "notify_key_leak.revoked.title"]


async def test_a_retrying_announcement_that_fails_never_hides_the_retry() -> None:
    announcer = Announcer([OperationResult.permanent_error("channel_not_found")])

    result = await _response(Revoker([TRANSIENT]), announcer).respond(message(), context(Steps()))

    assert (result.status, result.retry_after) == (OperationStatus.TRANSIENT_ERROR, 30)


async def test_a_refused_revocation_is_announced_once_and_reported_permanent() -> None:
    """The item dead-letters and keeps the report, so a fix can be followed by a replay."""
    revoker, announcer, steps = Revoker([REFUSED, REFUSED]), Announcer(), Steps()
    response = _response(revoker, announcer)

    first = await response.respond(message(), context(steps))
    again = await response.respond(message(), context(steps))

    assert (first.status, first.error_code) == (OperationStatus.UNAUTHORIZED, ErrorCode.UNAUTHENTICATED)
    assert again.status is OperationStatus.UNAUTHORIZED
    assert _titles(announcer) == ["notify_key_leak.refused.title"]


async def test_a_replay_after_a_fix_revokes_and_announces_the_revocation() -> None:
    revoker, announcer, steps = Revoker([REFUSED]), Announcer(), Steps()
    response = _response(revoker, announcer)
    await response.respond(message(), context(steps))

    result = await response.respond(message(), context(steps))

    assert result.is_success
    assert _titles(announcer) == ["notify_key_leak.refused.title", "notify_key_leak.revoked.title"]


async def test_a_refused_revocation_whose_announcement_is_transient_is_retried() -> None:
    announcer = Announcer([OperationResult.transient_error("slack down")])

    result = await _response(Revoker([REFUSED]), announcer).respond(message(), context(Steps()))

    assert result.status is OperationStatus.TRANSIENT_ERROR


@pytest.mark.parametrize("text", ["a gcntfy- key leaked", "", None, 7])
async def test_an_unreadable_report_calls_no_vendor_and_dead_letters(text: object) -> None:
    revoker, announcer, steps = Revoker(), Announcer(), Steps()

    result = await _response(revoker, announcer).respond(text, context(steps))

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert revoker.reports == []
    assert _titles(announcer) == ["notify_key_leak.unreadable.title"]
    assert steps.recorded == {"announced.unreadable"}


async def test_a_step_that_could_not_be_recorded_stops_before_the_announcement() -> None:
    """Another attempt may own the item: this one does nothing more."""
    announcer = Announcer()

    result = await _response(Revoker(), announcer).respond(message(), context(Steps(refuses=True)))

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert announcer.sent == []


class _AnnouncementUnrecorded(Steps):
    async def record(self, name: str) -> bool:
        return False if name.startswith("announced.") else await super().record(name)


async def test_a_posted_announcement_whose_step_is_not_recorded_is_still_finished() -> None:
    """A retry would post the same announcement again, so the result stays a success."""
    revoker, announcer, steps = Revoker(), Announcer(), _AnnouncementUnrecorded()

    result = await _response(revoker, announcer).respond(message(), context(steps))

    assert result.is_success
    assert len(revoker.reports) == 1 and len(announcer.sent) == 1
    assert steps.recorded == {"revoked"}


async def test_with_nowhere_to_announce_the_key_is_still_revoked_and_the_item_is_visible() -> None:
    revoker, announcer, steps = Revoker(), Announcer(), Steps()

    result = await _response(revoker, announcer, conversation=None).respond(message(), context(steps))

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.CONFIG_NOT_CONFIGURED)
    assert len(revoker.reports) == 1 and steps.recorded == {"revoked"}


async def test_unknown_facts_are_worded_and_long_values_are_cut() -> None:
    announcer = Announcer()

    await _response(Revoker(), announcer).respond(message(token="other", url="u" * 5000), context(Steps()))

    body = announcer.sent[0].body.parts[0][1]
    assert "notify_key_leak.unknown:en-US" in body
    assert "u" * 199 in body and "u" * 200 not in body


OUTCOMES: dict[str, tuple[str, Revoker]] = {
    "revoked": (message(), Revoker()),
    "already revoked": (message(), Revoker([OperationResult.success(data=Revocation.ALREADY_REVOKED)])),
    "not found": (message(), Revoker([OperationResult.success(data=Revocation.NOT_FOUND)])),
    "retrying": (message(), Revoker([TRANSIENT])),
    "refused": (message(), Revoker([REFUSED])),
    "unreadable": (message()[:-2], Revoker()),
    "key in the location": (message(url=f"https://example.com/{KEY}"), Revoker()),
}


@pytest.mark.parametrize("name", sorted(OUTCOMES))
async def test_no_log_announcement_result_or_step_carries_the_key(name: str) -> None:
    text, revoker = OUTCOMES[name]
    announcer, steps = Announcer(), Steps()

    with capture_logs() as logs:
        result = await _response(revoker, announcer).respond(text, context(steps))

    assert SECRET not in f"{logs}{announcer.sent}{result}{steps.recorded}"
