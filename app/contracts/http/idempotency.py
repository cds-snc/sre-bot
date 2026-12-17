"""Idempotency-Key requests: the header read, the key scoped to its caller and route, and the claim guard.

draft-ietf-httpapi-idempotency-key-header-09 (decisions/reliability.md, Idempotency-Key): the key is an
sf-string, read here also as the bare token most clients send, of 1 to ``max_chars`` characters from
``[A-Za-z0-9._:-]``. The claim key hashes the caller, the route and the key as a JSON array, so one caller's key never
matches another caller's or route's, and neither the raw key nor the caller reaches the store. The
fingerprint is SHA-256 over the validated request's canonical JSON, so a retry that only reformats the
body matches. The guard claims through ``IdempotencyStore``: a first request runs, the same body again
replays the stored result, another body is IDEMPOTENCY_KEY_REUSED (422) and a key still running is
IDEMPOTENCY_KEY_IN_PROGRESS (409, retry after a second).
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, final

from contracts.coordination import IdempotencyStore
from contracts.coordination.store import ClaimResult
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security.actor import ActorReference

IDEMPOTENCY_KEY_HEADER: Final = "Idempotency-Key"

_KEY = re.compile(r"[A-Za-z0-9._:-]+")
_IN_PROGRESS_RETRY_SECONDS: Final = 1
_FINGERPRINT: Final = "request_fingerprint"
_RESULT: Final = "result"


def parse_idempotency_key(header: str | None, *, max_chars: int) -> OperationResult[str]:
    """The key ``header`` carries, or a permanent error: IDEMPOTENCY_KEY_MISSING when absent, else INVALID."""
    if header is None:
        return OperationResult.permanent_error("Idempotency-Key is missing", ErrorCode.IDEMPOTENCY_KEY_MISSING)
    value = header.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    if len(value) > max_chars or _KEY.fullmatch(value) is None:
        return OperationResult.permanent_error("Idempotency-Key is not a valid key", ErrorCode.IDEMPOTENCY_KEY_INVALID)
    return OperationResult.success(value)


def scoped_claim_key(actor: ActorReference, route_id: str, key: str) -> str:
    """The store key for ``key`` sent by ``actor`` to ``route_id``: the route in clear, the rest hashed.

    The hash covers a JSON array of the fields, so no field value can shift a boundary between them.
    """
    fields = [actor.kind, actor.issuer, actor.subject, route_id, key]
    digest = hashlib.sha256(json.dumps(fields, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    return f"http:{route_id}:{digest}"


def request_fingerprint(payload: Mapping[str, Any]) -> str:
    """SHA-256 of ``payload`` (a validated request as JSON values) in canonical JSON: sorted keys, no spaces."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class IdempotentAttempt:
    """A begun request: run it and finish or abandon it when ``replay`` is None, else answer with ``replay``."""

    claim_key: str
    fingerprint: str
    claim_token: str | None = None
    replay: dict[str, Any] | None = None


@final
class IdempotentRequests:
    """The claim guard for Idempotency-Key requests over the idempotency store."""

    def __init__(self, store: IdempotencyStore) -> None:
        self._store = store

    def begin(self, claim_key: str, fingerprint: str) -> OperationResult[IdempotentAttempt]:
        """Claim ``claim_key``: an attempt to run, an attempt carrying the replay, or the 422 or 409 error."""
        claim = self._store.claim(claim_key)
        match claim.result:
            case ClaimResult.NEW:
                return OperationResult.success(IdempotentAttempt(claim_key, fingerprint, claim_token=claim.claim_token))
            case ClaimResult.COMPLETED:
                stored = claim.outcome or {}
                if stored.get(_FINGERPRINT) != fingerprint:
                    return OperationResult.permanent_error(
                        "Idempotency-Key is already used with another request", ErrorCode.IDEMPOTENCY_KEY_REUSED
                    )
                return OperationResult.success(IdempotentAttempt(claim_key, fingerprint, replay=stored.get(_RESULT) or {}))
            case _:
                return OperationResult.error(
                    OperationStatus.PERMANENT_ERROR,
                    "A request is outstanding for this Idempotency-Key",
                    ErrorCode.IDEMPOTENCY_KEY_IN_PROGRESS,
                    retry_after=_IN_PROGRESS_RETRY_SECONDS,
                )

    def finish(self, attempt: IdempotentAttempt, result: dict[str, Any]) -> bool:
        """Complete the claim with the fingerprint and ``result``; False when the claim was lost."""
        if attempt.claim_token is None:
            return False
        return self._store.complete(attempt.claim_key, {_FINGERPRINT: attempt.fingerprint, _RESULT: result}, attempt.claim_token)

    def abandon(self, attempt: IdempotentAttempt) -> bool:
        """Release the claim after a raised error, so a retry runs again; False when the claim was lost."""
        if attempt.claim_token is None:
            return False
        return self._store.release(attempt.claim_key, attempt.claim_token)
