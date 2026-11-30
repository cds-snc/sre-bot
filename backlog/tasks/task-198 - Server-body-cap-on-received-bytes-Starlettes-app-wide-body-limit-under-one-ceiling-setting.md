---
id: TASK-198
title: >-
  Server body cap on received bytes: Starlette's app-wide body limit under one
  ceiling setting
status: Done
assignee:
  - '@me'
created_date: '2026-11-27T16:46:00Z'
updated_date: '2026-11-30T16:38:00Z'
labels:
  - security
  - server
  - webhooks
milestone: m-4
dependencies: []
references:
  - decisions/security.md
  - decisions/webhooks.md
  - decisions/cloud-portability.md
priority: high
ordinal: 559000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
doc-11 row 22.3b; a single PR from origin/main, before 22.7 (TASK-37.4.2 mounts the new route). Created at TASK-37.2.2 planning (2026-11-27, human-approved Q6). server/body_size_middleware.py checks only Content-Length, so a chunked request without it skips the cap (OWASP API4:2023), and its 256 KiB ceiling ([server] webhook_max_body_bytes) is below webhooks.md's SNS cap of about twice SNS's 256 KiB message. The WAF excludes /hook/ from the managed rule set and sets no body limit there, so the app is the only body control: it is enforced in the app, the same on every platform, and an edge limit is optional defence in depth in deployment configuration.
Scope: replace the BaseHTTPMiddleware with plain ASGI middleware that counts received bytes on the webhook paths and answers 413 once the ceiling is passed, whether or not Content-Length is present; a declared Content-Length over the ceiling still answers 413 before reading. The ceiling setting default is 524288 (the largest protocol cap, TASK-37.2.2), with a validator keeping it a positive int. The legacy pins read the cap from settings.
Blast radius: every request under /hook/ and /api/v1/hook/; a defect would 413 or pass oversized bodies on the legacy route. Rollback: one revert. Change notice: none (no caller-visible change below the new ceiling).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A chunked body without Content-Length past the ceiling answers 413 and a route that declares a body never runs, while a route that streams stops at the ceiling; a declared Content-Length past it answers 413 with the body never read (test)
- [x] #2 The ceiling is one typed [server] setting, max_body_bytes, default 524288 and at least 1, replacing webhook_max_body_bytes; the TASK-36.2 413 pins pass reading it (test)
- [x] #3 The cap covers every route, including paths outside /hook/ and /api/v1/hook/ (test)
- [x] #4 decisions/security.md Request limits states the app-wide cap on received bytes, and decisions/errors-and-http.md records the interim 413 format owned by TASK-28 (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN v2 (2026-11-30), awaiting approval. Replaces the v1 draft shown in chat after a program-scope assessment. Base: main abeff06e. Single PR from origin/main, branch task-198-webhook-body-cap. Under the size gate: about 10 production LOC changed and about 85 deleted (2 files), plus tests and ADR lines.

Assessment
- A1 Streaming or buffering (AC #1 against W3's route): settled. webhooks.md section 3 caps per protocol and platform-transports.md says the protocol is known only after the instance lookup; TASK-37.2.2 D12 (approved) reads the body as a stream and answers 413 past the cap before verify. The lookup an oversize request can cost is bounded by TASK-49's pre-lookup limit. Practice: Go MaxBytesReader, FastAPI ("it can start running before FastAPI knows the total size") and Django enforce on read, inside the handler. AC #1 is worded too strongly; the design does not change.
- A2 Other routes: not a gap in the decision. security.md Request limits says "body size capped at the server", platform-transports.md says host middleware keeps the generic request limits, OWASP API4:2023 asks for a limit on all payloads. The code covers two prefixes since TASK-7, and no Migration line tolerates that. TASK-163 OQ4 and TASK-165.2 AC #6 cover only the 8 KB edge rule, a deployment control (cloud-portability.md). No upcoming task adds an app-wide cap, so it belongs here and AC #3 is replaced; TASK-203 is not created. Practice: app-wide limit with per-route changes (FastAPI, axum 2 MB, Django 2.5 MB, nginx 1 MB, Express 100 kB defaults).
- A3 Edge rule on /api/v1/hook/: owned by TASK-37.4.3 AC #4. No action here.
- A4 413 body format: errors-and-http.md wants problem+json for every non-2xx; TASK-28 owns it and its ACs do not name a 413. Starlette answers JSON for a counted body and plain text for a declared one.

Decisions
- D1 server.py adds starlette's RequestBodyLimitMiddleware app-wide; server/body_size_middleware.py is deleted. No path matching remains. Probed: the 36.2 lookup pins pass with it, and chunked and declared oversize bodies answer 413 with 0 record reads on both mounts (chunked is not capped today).
- D2 One [server] setting, max_body_bytes, Field(default=524288, ge=1), replacing webhook_max_body_bytes; SERVER__WEBHOOK_MAX_BODY_BYTES gets the RETIRED entry its script asks for. 524288 equals W3's largest protocol cap. Features keep smaller caps of their own.
- D3 FastAPI's own max_body_size (0.164.0, 2026-11-18) is not adopted here: it needs a FastAPI upgrade, which Renovate brings separately.
- D4 server/bot_middleware.py and its test are deleted (no other importer).
- D5 No new log event: the path holds the secret webhook id.

ADRs: security.md Request limits (app-wide, on received bytes, enforced in the app; edge limits are optional defence in depth; a route may start before the limit when it streams) with a Changes line; errors-and-http.md Migration tolerates the middleware's 413 body until TASK-28.

Task changes on approval: TASK-198 title, AC #1 and AC #3 reworded; TASK-28 gains an AC (the body-limit 413 is problem details). Hand-off in doc-11 for TASK-37.4.2 and TASK-37.4.3 (W3 edits those files): a test that max_body_bytes is at least every [webhooks] *_max_body_bytes; 37.4.3 AC #4's body-cap half is met here, its WAF half stays.

Tests first: middleware wiring (cap from the setting, env override, 0 and negative refused); a non-webhook POST route capped (chunked and declared); chunked 413 on both hook mounts with no record read and no post; a body at the cap served; an understated length counted; the two adversarial suites read the setting's default. tests/unit/server/test_max_body_size_middleware.py is deleted: it pins the deleted class.

Blast radius: every HTTP request. Production mounts no POST route but the webhook one today (access plugins are off). Newly accepted on the legacy webhook: 256 to 512 KiB bodies. Newly refused: chunked bodies over 512 KiB. A handler that never reads a body still runs when an oversize length is declared, then answers 413; no such production POST route exists. Rollback: one revert. No terraform, SSM name or data. Change notice: none.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30: plan v2 approved (human) after a program-scope assessment: the cap is app-wide (security.md and OWASP API4:2023 over the webhook-only AC #3), AC #1 follows TASK-37.2.2 D12, the interim 413 format is accepted until TASK-28. Title and ACs updated on that approval.

Implemented 2026-11-30 on main 6dbe9d65 (#1907, tests only, merged during planning). server.py installs Starlette's RequestBodyLimitMiddleware app-wide under [server] max_body_bytes; body_size_middleware.py and the uninstalled bot_middleware.py are deleted with their tests; SERVER__WEBHOOK_MAX_BODY_BYTES is in RETIRED. ADRs: security.md, errors-and-http.md, platform-entrypoints.md (its tolerated bot_middleware item). TASK-28 gained the 413 format AC.
Evidence: 18 tests red first; targeted 1067 passed; import contracts 16 kept, ownership, shape and seams OK; ruff clean; mypy 33 pre-existing errors in 11 untouched files; full pytest result in the final summary.
AC #1, #3: test_server_body_limit_enforce (routes outside the webhook paths), and the chunked 413 pins on both hook mounts. AC #2: test_server, the settings tests, the 36.2 pins. AC #4: the three ADR edits. No human check is open; no terraform, SSM name or data.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The request body cap covers every route on received bytes: Starlette's RequestBodyLimitMiddleware under [server] max_body_bytes (default 512 KiB). Full pytest 8554 passed; mypy 33 pre-existing errors in untouched files. One revert.
<!-- SECTION:FINAL_SUMMARY:END -->
