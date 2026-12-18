---
status: Accepted
date: 2026-07-06
applies: target
scope: How OperationResult and exceptions become HTTP responses.
---

# Errors at the HTTP Edge

## Context

Routes currently raise bare `HTTPException` with ad-hoc detail strings, including 5xx responses that leak exception class names and messages to callers. The design goal: one total mapping, one wire format, no internals on the wire.

## Decision

**Wire format:** RFC 9457 `application/problem+json` for every non-2xx, with `type` (`urn:problem:<slug>`), `title`, `status`, `detail`, and `request_id` (from [observability.md](observability.md) correlation).

**One map, in contracts:** `problem_for(result, *, request_id, detail=None) -> Problem` in `app/contracts/http/`, a pure function that every layer may import (a capability cannot import `app/server/`). A route that cannot serve a result raises `OperationFailed(result, detail=...)`; the host's one exception handler (`app/server/problems.py`) renders it as `application/problem+json` with the problem's headers. `problem_responses(*statuses)` documents those answers in OpenAPI `responses=`. The status map is total:

| OperationStatus | HTTP |
| --- | --- |
| `SUCCESS` | 200/201/204 per route; never a problem |
| `NOT_FOUND` | 404 |
| `TRANSIENT_ERROR` | 503 + `Retry-After` (seconds, rounded up) when `retry_after` present |
| `PERMANENT_ERROR` | 400, or the status of its `error_code`'s row: `PRECONDITION_FAILED` 412, `PRECONDITION_REQUIRED` 428, `INVALID_STATE` and `WRITE_CONFLICT` 409, `IDEMPOTENCY_KEY_REUSED` 422, `IDEMPOTENCY_KEY_IN_PROGRESS` 409 + `Retry-After` ([reliability.md](reliability.md), Idempotency-Key on HTTP; `IDEMPOTENCY_KEY_MISSING` and `IDEMPOTENCY_KEY_INVALID` keep the 400), `INCIDENT_RECORD_UNREADABLE` 500 (a stored record the bot cannot read is its own fault, so the answer is generic); a code for a state that forbids the action, or for a write that lost its guard after its bounded re-read, is 409, its row added, reviewed, when the code is first served over HTTP; a 422 row likewise |
| `UNAUTHORIZED` | 401 for `CREDENTIALS_MISSING` (bare `Bearer` challenge) and `TOKEN_REFUSED` (`Bearer error="invalid_token"`); 403 for `PERMISSION_DENIED`; **502 for any other code** |

**Only the caller's own credentials and permissions answer 401 or 403.** The caller codes are produced only by an HTTP entry point's authentication dependency, the host `Authenticator` and the `Authorizer` ([security.md](security.md), [authorization.md](authorization.md)). Any other `UNAUTHORIZED` result is the bot's own credential or configuration refused by a service it calls (a vendor client's `UNAUTHENTICATED` or `FORBIDDEN`, a raw AWS, Google or Slack code, `TENANT_MISMATCH`): the caller cannot fix it, so it is a generic 502 and its code goes only to the server log ([RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) 15.5.2 and 15.6.3; gateways translate an upstream credential refusal the same way). A forwarded vendor 401 would otherwise tell a client to drop a valid token.

**A resource the caller may not see answers 404, exactly as one that does not exist**, whatever the reason it is hidden, so the answer never confirms it exists ([RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.4) 15.5.4). A caller without the route's own permission gets 403 before any resource is read. The two 404s share one code and one `detail`. [AIP-211](https://google.aip.dev/211) prefers a 403 worded to confirm nothing; a 404 leaves a client one case to handle.

**Problem members.** `type` is `urn:problem:<slug>`: a 4xx's slug is its registered `error_code` in kebab case (the status phrase when the code is absent or unregistered, so an upstream's raw code never reaches the caller); a 5xx's is its status phrase. `title` is the status phrase. `detail` is only the caller-facing text the route passes for a 4xx, never `result.message`, which is for operators ([operation-result.md](operation-result.md)); a 5xx's `detail` is a fixed generic sentence. `title` and `detail` are English protocol text, sent with `Content-Language: en`: a client words the answer for its users from `type` ([RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html) 3.1.3 makes `title` advisory), and the bot's chat wording stays its only translated surface ([languages.md](languages.md)). The handler logs a 5xx once with its code and operator message; a 4xx is not logged there (a denial is logged where it is decided).

**A guarded write that finds its own change already applied answers 2xx**, as if it had just written it: a retried request whose first attempt succeeded is not a conflict.

**Conditional requests.** A resource written under a version guard sends its version as a strong, quoted, opaque `ETag` on each single-resource 2xx, and the same value in an `etag` body field so a listed item can be written back ([AIP-154](https://google.aip.dev/154)). `If-Match` is read once, by `contracts.http.IfMatch`, as [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) 13.1.1 evaluates it: `*` matches any current representation, a list matches through any of its tags, and the comparison is strong, so a weak tag, or a malformed or never-issued one, matches nothing (412, never 400); only the resource that issued a tag reads meaning into it. A write that must be conditional answers 428 when `If-Match` is absent ([RFC 6585](https://www.rfc-editor.org/rfc/rfc6585.html) 3), and 412 when it is false, including when its guard is lost after the condition held. A write that named no version (none required, or `*`) recomputes on a lost guard as [outbound-clients.md](outbound-clients.md) rules, bounded, then answers 409: the caller sent no condition, so 412 would be untrue ([RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) 15.5.10, 15.5.13; Google moved etag conflicts to `ABORTED` 409, [AIP-154](https://google.aip.dev/154)).

**Exception handlers registered once** on the app (`app/server/problems.py`): validation errors → 422 problem details; uncaught exceptions → 500 with a generic body (`detail` says nothing about the exception) and a full server-side log with traceback. 4xx `detail` is actionable for the caller; 5xx `detail` is generic, always.

**A 422 lists each failure in an `errors` member** (always present), in the form of [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html) §3's example: `detail`, `type` (the validator's error type), and a `pointer` (a JSON Pointer in its [RFC 6901](https://www.rfc-editor.org/rfc/rfc6901.html) §6 URI fragment form, percent-encoded, `#/field/0`) for a body member or a `location` (`query`, `path`, `header`, `cookie`) and `parameter` for a parameter. `detail` is the validator's message only for the error types Pydantic words from its template and the schema's constraints; a validator's own message (`value_error`, `assertion_error`), a type whose message carries a caller value (`union_tag_invalid` and the attribute errors) and a custom error type answer a fixed sentence, since their text can name the value refused. The list holds at most `[server] max_validation_errors` entries (default 20), and a pointer keeps its first 10 segments. It is built from each failure's location, message and type only, never the caller's input or the validator's context: FastAPI's default handler echoes the input through `jsonable_encoder`, so a body nested beyond the interpreter's recursion limit made the handler itself fail with a 500 (2026-12-10), and an echo copies whatever the caller sent into the answer. FastAPI documents a custom `RequestValidationError` handler as the way to change this body ([handling errors](https://fastapi.tiangolo.com/tutorial/handling-errors/)); RFC 9457 §3.2 allows extension members and does not standardise `errors`. OpenAPI documents every 422 as this problem. **The uncaught 500 is logged by the server:** Starlette sends the handler's answer and re-raises the exception to the server, whose line carries the traceback and the request id ([observability.md](observability.md)), so the handler adds no line of its own. The access event records that request's status 500 at INFO with `error.type` and no traceback, so the error is still logged once.

A caller over the bot's own rate limit gets a 429 problem (`urn:problem:caller-rate-limited`) with `Retry-After` in whole seconds, at least 1 ([security.md](security.md)): a `PERMANENT_ERROR` with the code `CALLER_RATE_LIMITED`. An upstream that throttles the bot (`RATE_LIMITED`, a `TRANSIENT_ERROR`) stays a 503, since the caller did nothing to slow down. The `RateLimit` header fields wait for their RFC ([draft](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/)).

## Consequences

- Callers get one error grammar; dashboards key on `type` + `request_id`.
- The webhook routes' current `f"...{e}"` 500s are eliminated by the uncaught-exception handler — leaking becomes impossible rather than discouraged.

## Checks

- Tests: `If-Match` parses `*`, a list and a quoted comma, and a weak or malformed tag matches nothing (`app/tests/unit/contracts/http/test_contracts_http_if_match_parse.py`).
- Tests: each status maps as tabled; an `UNAUTHORIZED` result without a caller code answers 502 with no challenge and no code; an injected exception yields a 500 whose body contains no exception text; 429 carries `Retry-After`.
- grep: no `HTTPException(status_code=5` with interpolated exception text.
- Tests: a validation failure answers 422 problem details whose `errors` entries never carry the caller's input; a body nested beyond the interpreter's recursion limit answers 422, not 500; the 422 list stops at the configured cap (`app/tests/integration/server/test_server_problem_validation_errors.py`, `test_server_problem_uncaught_exception.py`).

## Migration

Ticket: TASK-28 (middleware/edge trio). Tolerated until closed: bare `HTTPException` in existing routes and their local status maps (the access routes); the body limit's 413, which Starlette answers as plain text or JSON. New routes raise `OperationFailed` from day one.

**Changes:**
- 2026-12-08: the map moves to `contracts/http/` (`problem_for`, `OperationFailed`, one host handler), since capabilities cannot import `server/`; only the caller codes answer 401/403 and any other `UNAUTHORIZED` is a generic 502; 412 and 428 rows; problem members and their English text; a guarded write found already applied answers 2xx (TASK-28.5, human).
- 2026-12-09: 409 rows for `INVALID_STATE` and `WRITE_CONFLICT`, and the rule that a state or write conflict is 409 once a code is served over HTTP; a Conditional requests paragraph (strong opaque ETag and an `etag` field, `If-Match` per RFC 9110 13.1.1 through one parser in `contracts/http`, 428 absent, 412 false, a write that named no version recomputes and then answers 409) (TASK-37.6.1.2 plan v2, human).
- 2026-12-10: validation errors and uncaught exceptions answer as problem details through the host's handlers; a 422 lists `detail`, `type` and a `pointer` or a `location` and `parameter` per failure, never the caller's input, capped by `[server] max_validation_errors`; the uncaught 500 is logged by the server, not twice; OpenAPI documents the 422 problem (TASK-28.6, SEC.2 plan OQ1, human).
- 2026-12-11: `CALLER_RATE_LIMITED` is 429 with `Retry-After`; an upstream `RATE_LIMITED` stays 503 (TASK-31.3).
- 2026-12-14: a resource hidden from the caller answers the same 404 as a missing one; a stored record the bot cannot read is a generic 500 (TASK-165.2 plan v2 OQ3, human).
- 2026-12-17: rows for the Idempotency-Key codes: reused 422, in progress 409 with `Retry-After`, missing and invalid 400 (TASK-165.2.4, human).
- 2026-12-18: the uncaught 500 is also recorded on the request's access event (status, `error.type`, no traceback); the error line stays the server's (TASK-232, human).
