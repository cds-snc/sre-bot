---
id: TASK-37.6.1.2.1
title: >-
  Conditional requests and conflict statuses: If-Match parser, 409 rows and the
  admin write recompute (dark)
status: Done
assignee: []
created_date: '2026-12-09T17:17:00Z'
updated_date: '2026-12-09T17:40:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies: []
parent_task_id: TASK-37.6.1.2
priority: high
ordinal: 582000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 1 of TASK-37.6.1.2 (plan v2, human-approved 2026-12-09), row 22.6f.1. Dark: no route calls the changed code.

Scope:
- contracts/http/conditional.py: IfMatch parsed as RFC 9110 13.1.1 ("*", a list of strong entity tags; a weak or malformed tag matches nothing) and strong_etag for an opaque value, shared with later API writers.
- contracts/http/problem.py: INVALID_STATE and the new WRITE_CONFLICT answer 409.
- WebhookAdmin: update, disable and enable take a RevisionMatch built from the If-Match tags. A named revision that differs is PRECONDITION_FAILED. A write that named no revision ("*" or none: disable, enable, replay) re-reads and re-plans on a lost guard up to [webhooks] admin_write_attempts, then answers WRITE_CONFLICT.
- decisions/errors-and-http.md: a Conditional requests paragraph and the conflict rule; decisions/webhooks.md 5b: 412 when the call named a revision, else 409.

Production: none (dark). Revert: one revert. Change notice: none.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 IfMatch parses '*', a list of strong entity tags, and refuses to match a weak or malformed tag; strong_etag quotes an opaque value and rejects one that cannot be an entity tag (tests)
- [x] #2 problem_for answers 409 for INVALID_STATE and WRITE_CONFLICT; errors-and-http.md carries the rows, the conflict rule and the Conditional requests paragraph (test + review)
- [x] #3 update, disable and enable compare the stored revision with a RevisionMatch: a named revision that differs is PRECONDITION_FAILED, '*' matches any, tags the API never issued match none (tests)
- [x] #4 A lost guard on a write that named a revision stays PRECONDITION_FAILED; on one that named none (disable, enable, replay, '*') the service re-reads and re-plans up to admin_write_attempts and then answers WRITE_CONFLICT, each refusal audited (tests)
- [x] #5 webhooks.md 5b states the 412 and 409 split and the bounded re-read (review)
- [x] #6 ruff, the five make checks and check-task-references, mypy (no new errors) and pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (2026-12-09, from TASK-37.6.1.2 plan v2, human-approved). About 140 production lines, 8 files, dark.

1. contracts/http/conditional.py (new) and contracts/http/__init__.py:
   - IfMatch (frozen: tags: frozenset[str] of strong opaque-tag values, any: bool) with IfMatch.parse(header: str | None) -> IfMatch | None. None when the header is absent. "*" alone is any. Otherwise a comma list of entity tags per RFC 9110 8.8.3 (a comma inside quotes stays in the tag); weak tags (W/) are dropped, since If-Match compares strongly (13.1.1). A malformed header keeps the tags it could read, possibly none, so it matches nothing (412, never 400).
   - IfMatch.matches(tag) -> bool.
   - strong_etag(opaque) -> '"<opaque>"'; ValueError for a value holding a DQUOTE or a character outside etagc.
2. contracts/operations/codes.py: WRITE_CONFLICT. contracts/http/problem.py: rows INVALID_STATE 409 and WRITE_CONFLICT 409.
3. capabilities/webhooks/domain/admin.py: RevisionMatch (frozen: revisions: frozenset[int], any_revision: bool) with matches(revision) and from_tags(tags, *, any_revision); revision_tag(revision) -> str, the opaque value of the ETag (decimal). A tag that is not a canonical decimal names no revision.
4. capabilities/webhooks/settings.py and config/base.toml: admin_write_attempts (default 2, 1..5): how many times an unconditional admin write reads and plans before WRITE_CONFLICT.
5. capabilities/webhooks/interfaces.py and service.py: update, disable and enable take if_match: RevisionMatch | None.
   - update: None stays 428.
   - _write: a write is conditional when if_match names revisions (not any). A conditional write gets one attempt: a mismatch, or a lost guard (not this call's write id), is PRECONDITION_FAILED. An unconditional write (None or any) loops up to admin_write_attempts: read, unreadable -> INVALID_STATE, plan (already in state -> success with no write), guarded write; a lost guard reads again; past the bound WRITE_CONFLICT.
   - replay: the same loop over the item read and the guarded replace; a state no longer replayable is INVALID_STATE; past the bound WRITE_CONFLICT.
   - Each refusal is audited once, as now.
6. decisions/errors-and-http.md: table rows (409 for INVALID_STATE and WRITE_CONFLICT; a code for a state that forbids the action or for a write conflict is 409, its row added when first served over HTTP); a Conditional requests paragraph (strong quoted opaque ETag and an etag body field; If-Match per RFC 9110 13.1.1, '*' any, weak never; 428 missing, 412 false; an unconditional write re-reads on a lost guard per outbound-clients.md, then 409); Checks; Changes 2026-12-09.
   decisions/webhooks.md 5b: "a guard reported unmet ... is a 412 when the call named a revision; otherwise the write reads and plans again, bounded, then a 409"; Changes 2026-12-09.

Tests (TDD):
- tests/unit/contracts/http/test_contracts_http_if_match_parse.py: absent, "*", a list, a quoted comma, weak dropped, malformed, strong_etag round trip and refusals. AC #1
- tests/unit/contracts/http/test_contracts_http_problem_map.py: the two 409 rows. AC #2
- tests/unit/capabilities/webhooks/test_webhooks_admin_revision_match.py: from_tags, revision_tag, non-canonical tags. AC #3
- test_webhooks_admin_instance_updates.py: calls move to RevisionMatch; '*' matches; tags never issued match none; a named revision's lost guard stays 412; disable without If-Match re-plans after another writer (succeeds; already disabled -> no write), and WRITE_CONFLICT past the bound. AC #3, #4
- test_webhooks_admin_delivery_replays.py: a lost replace re-reads and replays; a state changed to done -> INVALID_STATE; past the bound WRITE_CONFLICT. AC #4
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 implemented (plan approved by the human the same day, TASK-37.6.1.2 plan v2).

Built:
- contracts/http/conditional.py: IfMatch.parse (RFC 9110 13.1.1: "*" any; a list of strong tags, a quoted comma kept; weak tags dropped; parsing stops at the first unreadable element, so a malformed header matches nothing) and IfMatch.matches; strong_etag (visible ASCII without DQUOTE, else ValueError). Exported from contracts.http.
- ErrorCode.WRITE_CONFLICT; problem.py rows INVALID_STATE 409 and WRITE_CONFLICT 409.
- domain/admin.py: RevisionMatch (revisions, any_revision; from_tags drops a tag that is not canonical decimal; names_revision) and revision_tag.
- [webhooks] admin_write_attempts (default 2, 1..5) in settings.py and base.toml.
- WebhookAdmin (interfaces.py, service.py): update, disable and enable take RevisionMatch | None. A write naming a revision gets one attempt (mismatch or lost guard: PRECONDITION_FAILED). One naming none (None or "*") and replay read and plan again on a lost guard up to admin_write_attempts, then WRITE_CONFLICT; already in the target state is a success without a write; a delivery no longer replayable is INVALID_STATE. Each refusal is audited once.
- decisions/errors-and-http.md: the table row and conflict rule, a Conditional requests paragraph, a Checks line, Changes 2026-12-09. decisions/webhooks.md 5b and Changes 2026-12-09.
- Tests: test_contracts_http_if_match_parse.py (new), test_contracts_http_problem_map.py (409 rows), test_webhooks_admin_revision_match.py (new); the admin update and replay tests gained the bounded re-read cases; admin_fakes.py holds Interleaved (moved from the update tests; per-attempt changes, a guarded-update count) and named/ANY_REVISION.

Size: about 215 production lines added in 9 files (one new), one subsystem plus the contracts rows; dark (no route calls WebhookAdmin).

Verification:
- cd app && uv run ruff check . -> All checks passed!; ruff format --check -> 1536 files already formatted
- make check-import-contracts -> Contracts: 19 kept, 0 broken; check-settings-key-ownership OK; check-package-shape OK (2 baselined); check-test-seams OK (38 and 4 baselined); check-task-references OK (89 baselined)
- uv run mypy . --exclude '(?:^|/)\.venv(?:/|$)' -> Found 28 errors in 8 files (checked 566 source files): the baseline, all in untouched modules/webhooks, modules/role and infrastructure/i18n files
- uv run pytest tests --ignore=tests/smoke -> 9746 passed, 11 warnings in 338.38s

Shared with Lane A's open #1951: contracts/operations/codes.py, a different line (its INCIDENT_ROLE_REQUIRED; this WRITE_CONFLICT at the end).

Review follow-up (#1959, two review threads): RevisionMatch.from_tags discards a canonical decimal longer than 19 digits before conversion, so an oversized If-Match tag is a non-matching revision (412) instead of a conversion error (500); IfMatch reads a tag only from etagc (visible ASCII other than a double quote, and obs-text), so a control, space, DEL or non-Latin-1 character makes the header malformed and the condition false. Both as decisions/errors-and-http.md Conditional requests already states; tests added in the two parser test files.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Conditional requests and conflict statuses (dark): contracts.http IfMatch and strong_etag per RFC 9110 13.1.1; INVALID_STATE and WRITE_CONFLICT answer 409; WebhookAdmin writes take a RevisionMatch, a write naming a revision gets one attempt (412), one naming none re-reads and re-plans up to [webhooks] admin_write_attempts and then answers WRITE_CONFLICT; errors-and-http.md Conditional requests and conflict rule, webhooks.md 5b. Gates green: ruff, five make checks and task references, mypy at the 28/8 baseline, pytest 9746 passed.
<!-- SECTION:FINAL_SUMMARY:END -->
