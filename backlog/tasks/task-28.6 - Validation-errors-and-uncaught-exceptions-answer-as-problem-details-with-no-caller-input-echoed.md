---
id: TASK-28.6
title: >-
  Validation errors and uncaught exceptions answer as problem details, with no
  caller input echoed
status: Done
assignee: []
created_date: '2026-12-10T22:26:00Z'
updated_date: '2026-12-10T23:08:00Z'
labels:
  - security
  - observability
milestone: m-4
dependencies: []
references:
  - decisions/errors-and-http.md
  - decisions/security.md
parent_task_id: TASK-28
priority: high
ordinal: 590000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row SEC.2a (doc-11). FastAPI's default validation handler echoes each error's input through jsonable_encoder. A deeply nested JSON body therefore makes the handler itself raise RecursionError, and any public JSON route answers 500 with a logged traceback; that includes the legacy /hook/{id}, which an unauthenticated caller can reach, and the 500 trips the SRE Bot Errors alarm. Implement errors-and-http.md's two remaining handlers in the host's problem module: RequestValidationError -> 422 problem details listing each failure's location, message and type, never its input or context, and Exception -> generic 500 problem details. Reproduced in a test, never in production.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A request failing validation answers 422 application/problem+json whose errors entries carry detail, type and either pointer (body) or location and parameter (query, path, header, cookie), never the caller's input, at most [server] max_validation_errors entries (test)
- [x] #2 A JSON body nested 5,000 deep on a public route answers 422, not 500 (test)
- [x] #3 An uncaught exception answers a generic 500 problem details with no exception text, carrying the request id, and still reaches the server, which logs it once with the traceback (test)
- [x] #4 OpenAPI documents every 422 as application/problem+json with the errors member (test)
- [x] #5 errors-and-http.md (rule, Checks, Migration, Changes) and security.md (Changes) are updated
- [x] #6 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human, H68; SEC.2 plan tmp/sec-2/plan.md, OQ1 (a)). Row SEC.2a.

**Description.** FastAPI's default validation handler echoes each error's `input` through `jsonable_encoder`. A deeply nested JSON body therefore makes the handler itself raise `RecursionError`, and any public JSON route answers 500 with a logged traceback. That includes the legacy `/hook/{id}`, which an unauthenticated caller can reach. Implement errors-and-http.md's two remaining handlers in the host's problem module: `RequestValidationError` → 422 problem details listing each error's `loc`, `type` and `msg`, never `input` or `ctx`, and `Exception` → generic 500 problem details, logged once with the traceback.

**Changes.**
1. `app/server/problems.py`:
   - `install_problem_handler` also registers `RequestValidationError` and `Exception` handlers.
   - **422.** `type` and `title` come from the existing `problem_for` table, or a new `VALIDATION_FAILED` row in `contracts/http` if none fits; this is checked against Lane B's TASK-28.5 contract at implementation.
     - An `errors` extension member, following RFC 9457 §3's example: each entry has `detail` (Pydantic's `msg`), `pointer` (an RFC 6901 JSON Pointer for body locations), `location` (`body`, `query`, `path` or `header`) for the others, and `type` (Pydantic's error type).
     - Built from `exc.errors()` reading only `loc`, `msg` and `type`, never `input`, `ctx` or `url`.
     - Capped at a typed setting `[server] max_validation_errors` (default 20). Each pointer is truncated to its first 10 segments.
     - `request_id` comes from contextvars. `Content-Language: en`. Media type `application/problem+json`.
     - It does no recursion over caller data, so it is safe at any nesting depth.
   - **500.** Generic `detail`. Logged once as `unhandled_exception` with `exc_info` at ERROR. The body contains no exception text.
2. `app/server/configuration/server_settings.py`: `max_validation_errors: int = Field(default=20, ge=1, description=...)`.
3. **decisions/errors-and-http.md.**
   - The Migration "Tolerated until" line drops the FastAPI 422 and Starlette 500.
   - A Changes line: 2026-12-1x, validation errors list `loc`, `type` and `msg` only, never the caller's input, capped by a setting; the handlers are in place.
   - Checks gain: "a body nested beyond the interpreter's recursion limit answers 422, not 500".
4. **decisions/security.md** Changes: one line for the deep-nesting 500 and its fix.
   - This is a shared file with Lane B; it is a Changes-list line only.
5. **Tests** (TDD, failing first):
   - `tests/integration/server/test_server_problem_validation_errors.py`:
     - a wrong type answers 422 problem details whose `errors` entries carry `detail`, `pointer` or `location`, and `type`, and no `input`;
     - a secret-looking field value never appears in the body;
     - 5,000-deep nesting on a `dict | str` body answers 422;
     - more than 20 errors are capped;
     - `request_id` equals `X-Request-ID`.
   - `tests/integration/server/test_server_problem_uncaught_exception.py`:
     - an injected exception answers 500 problem details with no exception text;
     - it is logged once with the traceback (TASK-28 AC #3, first half).
   - `tests/integration/legacy_surface/…`: an existing assertion that reads FastAPI's `detail` list, if any, is updated. The rg check is done at implementation.

**Size.** About 120 production LOC, about 6 files. One subsystem (server error handling).

**ACs.**
1. A request failing validation answers 422 `application/problem+json` whose `errors` entries carry `detail`, `pointer` or `location`, and `type` only, at most `[server] max_validation_errors` (test).
2. A JSON body nested 5,000 deep on a public route answers 422, not 500, and logs no traceback (test).
3. An uncaught exception answers a generic 500 problem details, logged once with the traceback (test).
4. errors-and-http.md and security.md are updated (Migration, Changes, Checks).
5. ruff, mypy (no new errors in touched files), the make checks, and pytest tests --ignore=tests/smoke pass.
6. After deploy: `/version` serves the merge.

The legacy-route check stays a test. A production probe would raise the very alarm this fixes.

**Blast radius.**
- Every 422 body changes from FastAPI's `{"detail": [...]}` to problem details.
- Callers that parse 422 bodies:
  - the legacy `/hook` senders (rare; most send valid JSON or text);
  - `/api/v1/webhooks` admin (403 for everyone today);
  - the access routes (off).
- Rollback: one `git revert`.

**Change notice.** Informational, for developers calling the API: the 422 shape. Drafted at implementation.

---
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 (implementation, from the approved plan; refinements found at implementation):
- Uncaught 500: the handler adds no log line. Starlette's ServerErrorMiddleware always re-raises to the server after sending the handler's answer, and uvicorn's line already goes through the pipeline with the traceback and the request id (server/request_id.py keeps the binding when an exception escapes). A handler line would log every 500 twice. The test shows the exception still reaches the server and the handler logs nothing more.
- 422 entries: a parameter failure carries location and parameter (the plan had location alone, which does not say which parameter failed). An invalid-JSON body points at the root (#), because FastAPI puts the decoder's character offset in loc. Each pointer segment is cut to 64 characters, since a dict key in loc is the caller's own key.
- OpenAPI: every documented 422 is rewritten to the problem schema with the errors member, and FastAPI's HTTPValidationError and ValidationError components are dropped. Without this the description would misstate the answer, and TASK-214's Schemathesis suite validates responses against it.
- type is urn:problem:unprocessable-content, from the status phrase (errors-and-http.md: a 4xx without a registered code); no contracts/http row was needed.
- Reproduction: the 5,000-deep body on the legacy dict | str signature failed before the change with RecursionError in fastapi/encoders.py (jsonable_encoder), called from the default handler.
- New key [server] max_validation_errors = 20 in config/base.toml.
Gates: ruff and format clean; lint-imports 19 kept; settings-key-ownership, package-shape, test-seams and task-references OK; mypy 28 errors in 8 files (the main baseline, none in touched files).

The plan's 'after deploy: /version serves the merge' AC is not kept on the task: the task closes with its PR (session prompt), and the next Lane A session reads /version for this merge, which is also TASK-160's deploy half.

Full pytest tests --ignore=tests/smoke: 10200 passed (22:35 UTC, under the shared lock); the invalid-JSON root pointer was added during that run, so tests/integration/server and tests/unit/server were rerun after it: 761 passed.

2026-12-10 (Copilot review on #1979, four threads, all fixed): (1) msg could still carry input (a validator's ValueError text, e.g. geolocate's 'Invalid IP address format: {v}', and union_tag_invalid's tag): detail is the validator's message only for Pydantic-defined types worded from their template and schema constraints; value_error, assertion_error, union_tag_invalid, get_attribute_error, no_such_attribute and custom types answer 'The value is not valid.'; (2) pointer segments are percent-encoded after RFC 6901 escaping (RFC 6901 section 6 fragment form); (3) the entry schema is oneOf a body failure (pointer required) and a parameter failure (location and parameter required); (4) errors is required in the 422 schema. errors-and-http.md 422 paragraph amended to match. Tests added first (5 failing), then green: server and geolocate suites 773 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Validation errors answer 422 problem details with an errors member (detail, type, and a pointer or a location and parameter), built from loc, msg and type only and capped by [server] max_validation_errors (20); uncaught exceptions answer a generic 500 problem with the request id and are logged once, by the server. The 5,000-deep body that made FastAPI's default handler fail with RecursionError (500 on the unauthenticated legacy /hook, raising the errors alarm) now answers 422. OpenAPI documents the 422 problem. errors-and-http.md and security.md amended.
<!-- SECTION:FINAL_SUMMARY:END -->
