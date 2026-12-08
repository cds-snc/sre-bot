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
| `PERMANENT_ERROR` | 400, or the status of its `error_code`'s row: `PRECONDITION_FAILED` 412, `PRECONDITION_REQUIRED` 428; a 409 or 422 row is added, reviewed, by its first consumer |
| `UNAUTHORIZED` | 401 for `CREDENTIALS_MISSING` (bare `Bearer` challenge) and `TOKEN_REFUSED` (`Bearer error="invalid_token"`); 403 for `PERMISSION_DENIED`; **502 for any other code** |

**Only the caller's own credentials and permissions answer 401 or 403.** The caller codes are produced only by an HTTP entry point's authentication dependency, the host `Authenticator` and the `Authorizer` ([security.md](security.md), [authorization.md](authorization.md)). Any other `UNAUTHORIZED` result is the bot's own credential or configuration refused by a service it calls (a vendor client's `UNAUTHENTICATED` or `FORBIDDEN`, a raw AWS, Google or Slack code, `TENANT_MISMATCH`): the caller cannot fix it, so it is a generic 502 and its code goes only to the server log ([RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) 15.5.2 and 15.6.3; gateways translate an upstream credential refusal the same way). A forwarded vendor 401 would otherwise tell a client to drop a valid token.

**Problem members.** `type` is `urn:problem:<slug>`: a 4xx's slug is its registered `error_code` in kebab case (the status phrase when the code is absent or unregistered, so an upstream's raw code never reaches the caller); a 5xx's is its status phrase. `title` is the status phrase. `detail` is only the caller-facing text the route passes for a 4xx, never `result.message`, which is for operators ([operation-result.md](operation-result.md)); a 5xx's `detail` is a fixed generic sentence. `title` and `detail` are English protocol text, sent with `Content-Language: en`: a client words the answer for its users from `type` ([RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html) 3.1.3 makes `title` advisory), and the bot's chat wording stays its only translated surface ([languages.md](languages.md)). The handler logs a 5xx once with its code and operator message; a 4xx is not logged there (a denial is logged where it is decided).

**A guarded write that finds its own change already applied answers 2xx**, as if it had just written it: a retried request whose first attempt succeeded is not a conflict.

**Exception handlers registered once** on the app: validation errors → 422 problem details; uncaught exceptions → 500 with a generic body (`detail` says nothing about the exception) and a full server-side log with traceback. 4xx `detail` is actionable for the caller; 5xx `detail` is generic, always.

Rate-limit rejections follow the same format: 429 problem details with `Retry-After` ([security.md](security.md)).

## Consequences

- Callers get one error grammar; dashboards key on `type` + `request_id`.
- The webhook routes' current `f"...{e}"` 500s are eliminated by the uncaught-exception handler — leaking becomes impossible rather than discouraged.

## Checks

- Tests: each status maps as tabled; an `UNAUTHORIZED` result without a caller code answers 502 with no challenge and no code; an injected exception yields a 500 whose body contains no exception text; 429 carries `Retry-After`.
- grep: no `HTTPException(status_code=5` with interpolated exception text.

## Migration

Ticket: TASK-28 (middleware/edge trio). Tolerated until closed: bare `HTTPException` in existing routes and their local status maps (the access routes); FastAPI's own validation 422 and Starlette's uncaught 500, which are not problem details yet; the body limit's 413, which Starlette answers as plain text or JSON. New routes raise `OperationFailed` from day one.

**Changes:**
- 2026-12-08: the map moves to `contracts/http/` (`problem_for`, `OperationFailed`, one host handler), since capabilities cannot import `server/`; only the caller codes answer 401/403 and any other `UNAUTHORIZED` is a generic 502; 412 and 428 rows; problem members and their English text; a guarded write found already applied answers 2xx (TASK-28.5, human).
