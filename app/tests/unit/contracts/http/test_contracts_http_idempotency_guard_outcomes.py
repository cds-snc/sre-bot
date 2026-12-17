"""The idempotent-request guard turns a claim into run, replay, 422 or 409.

The guard runs over the in-memory conditional-write store behind the real
IdempotencyStore facade, so claim, complete and release behave as in
production. A first request runs and completes with its fingerprint and
result; the same body again replays the result; another body under the same
key is idempotency_key_reused; a key still running is idempotency_key_in_progress
with a retry hint; an abandoned attempt frees the key for a retry.
"""

import pytest

from contracts.coordination import IdempotencyStore, ReadFailurePolicy
from contracts.http.idempotency import IdempotentRequests
from contracts.operations import ErrorCode, OperationStatus
from infrastructure.coordination import InMemoryConditionalWriteStore

pytestmark = pytest.mark.unit

CLAIM_KEY = "http:incidents.declare:abc"


@pytest.fixture
def requests() -> IdempotentRequests:
    store = InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)
    return IdempotentRequests(IdempotencyStore(store, read_failure_policy=ReadFailurePolicy.FAIL_CLOSED))


def test_a_first_request_runs_and_its_completion_replays_for_the_same_body(requests: IdempotentRequests) -> None:
    first = requests.begin(CLAIM_KEY, "fp-1")
    assert first.is_success and first.data is not None
    assert first.data.replay is None

    assert requests.finish(first.data, {"incident_id": "i-1"})

    again = requests.begin(CLAIM_KEY, "fp-1")
    assert again.is_success and again.data is not None
    assert again.data.replay == {"incident_id": "i-1"}


def test_another_body_under_a_completed_key_is_reused(requests: IdempotentRequests) -> None:
    first = requests.begin(CLAIM_KEY, "fp-1")
    assert first.data is not None
    requests.finish(first.data, {"incident_id": "i-1"})

    other = requests.begin(CLAIM_KEY, "fp-2")

    assert other.status is OperationStatus.PERMANENT_ERROR
    assert other.error_code == ErrorCode.IDEMPOTENCY_KEY_REUSED


@pytest.mark.parametrize("fingerprint", ["fp-1", "fp-2"])
def test_a_key_still_running_is_in_progress_with_a_retry_hint(requests: IdempotentRequests, fingerprint: str) -> None:
    requests.begin(CLAIM_KEY, "fp-1")

    duplicate = requests.begin(CLAIM_KEY, fingerprint)

    assert duplicate.status is OperationStatus.PERMANENT_ERROR
    assert duplicate.error_code == ErrorCode.IDEMPOTENCY_KEY_IN_PROGRESS
    assert duplicate.retry_after == 1


def test_an_abandoned_attempt_frees_the_key_for_a_retry(requests: IdempotentRequests) -> None:
    first = requests.begin(CLAIM_KEY, "fp-1")
    assert first.data is not None

    assert requests.abandon(first.data)

    retry = requests.begin(CLAIM_KEY, "fp-2")
    assert retry.is_success and retry.data is not None
    assert retry.data.replay is None
