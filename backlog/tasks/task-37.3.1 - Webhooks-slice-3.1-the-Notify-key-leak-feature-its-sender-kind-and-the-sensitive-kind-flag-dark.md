---
id: TASK-37.3.1
title: >-
  Webhooks slice 3.1: the Notify key-leak feature, its sender kind and the
  sensitive-kind flag (dark)
status: Done
assignee:
  - '@me'
created_date: '2026-11-30T17:07:00Z'
updated_date: '2026-11-30T19:25:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.3
  - TASK-25.8
references:
  - decisions/webhooks.md
  - decisions/reliability.md
  - decisions/platform-entrypoints.md
parent_task_id: TASK-37.3
priority: high
ordinal: 560000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack W layer W4b, split from TASK-37.3 (human, 2026-11-30; the size gate tripped). The Notify key-revocation handler as a small feature package registered through the webhooks hookspec, the api_key_detected sender kind with its example, the sensitive-kind flag, and the move of the [notify_api_key_leak] settings class into the feature (absorbs TASK-161, archived with this task's plan). Design input: TASK-37.3 plan D11-D16 and section 8 (Q5, Q6, Q7), awaiting approval. Production: dark for deliveries; the settings move changes one import in the live legacy handler. Change notice: none. Planned in full at pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The handler lives in its own feature package, is registered by id through the webhooks hookspec, finds the key in linear time and revokes it with async httpx through the TASK-25.8 Notify client under its own timeout settings (test)
- [x] #2 A confirmed outcome never repeats for a delivery id; an unfinished attempt is re-executed as reliability.md rules; a failed announcement never revokes again (test)
- [x] #3 No log, exception, fallback post or consumer carries the key, and a sensitive kind's stored envelope is emptied once the item is done (test)
- [x] #4 The api_key_detected kind and its example load, carry both languages (French reviewed by a human) and pass injection cases (check + review)
- [x] #5 A kind whose handler id no plugin registered fails boot naming the kind (test)
- [x] #6 The package is in product-scope.md's area table and its enablement key in that area's table; the webhooks key stays in that area (check)
- [x] #7 [notify_api_key_leak] is owned by one settings class, in the feature; the legacy handler reads it from there with its pins unchanged (test + make check-settings-key-ownership)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN v2, 2026-11-30, APPROVED (human, 2026-11-30: Q1 as S1, R1-R5). Stack W layer W4b, on stack-w/task-37.3.1-notify-key-leak above W4 (3c12bc81, #1914). Builds on TASK-37.3 plan D11-D16 and section 8, with D14 and D15 corrected by E7 and E8.

## 0. Size gate: trips (LOC, files, two subsystems, a verbatim move beside new code)
Estimate: ~600 production LOC of Python in ~23 files, plus 2 kind YAML, 2 catalogues, configuration and 6 ADR edits. D11-D16's ~380 was low (it left out the port, provider and wording modules).
- S1 (approved, human 2026-11-30): one PR under a size exception, two code commits. Commit 1 is the verbatim settings move (~22 moved lines, 3 production importers repointed). Commit 2 is everything new, and all of it is dark: no route is mounted, so no path reaches the handler. Precedent: implementation-planning "Counting a move" (a verbatim move plus dark additions may share one PR when reviewable as two commits: TASK-25.10.2, TASK-145.9.1), and row 22.3's dark exception (~1,150 LOC).
- S2 (not chosen): two layers. Commit 1 becomes its own layer below (a new subtask, TASK-37.3.2), which keeps doc-2's "never mix a mechanical move with a behaviour change in one layer" to the letter. Cost: one more review and rebase round on a four-layer stack.
Slicing the flag from the feature is not proposed: the flag has no consumer without the kind, and the kind fails boot without the handler.

## 1. Facts found
- N1 Notify's endpoint (cds-snc/notification-api app/api_key/rest.py and app/dao/api_key_dao.py, read 2026-11-30) finds a key by prefix, the last 36 characters and the service id at [-73:-37], with at least 79 characters. 201 also for an already expired key. 200 for any lookup exception, so 200 means "not found or Notify could not look it up", never "already revoked"; it logs the token itself on that path. 400 for a missing field; 401 for a bad issuer. Legacy wording "may have already been revoked" is wrong.
- N2 httpx `timeout=2` is 2 s per phase (connect, write, read, pool), so one call can take about 8 s, past the 5 s inbox deadline: the call also needs a total bound.
- N3 An unmatched delivery has no kind, so the `sensitive` flag cannot protect it. TASK-37.4.1 gives every SNS instance all ten kinds, so "no body when the instance lists a sensitive kind" would blank every unmatched SNS fallback.
- N4 Kinds are tried in the instance's order: a leak text that another kind matches first (iam-user matches "IAM User" anywhere and posts the text whole) posts the key. Legacy tried the leak pattern first (priority 60).
- N5 Destinations with triage call consumers' `actions(event)`, not only `consume`: both must be skipped.
- N6 Inbox `_replace` never writes `envelope`; emptying it needs a guarded write that also sets it.
- N7 A kind's field value is cut at 4,096 characters, and neutralised first (the key is ASCII, so unchanged).
- N8 Logging renders no local variables (no show_locals; the dev renderer is the plain formatter). httpx logs method and URL at INFO, no body. The redaction works on dict keys, so an exception's text is not masked: no exception may hold the key.
- N9 Completed claims live [coordination] record_ttl_seconds = 3,600 s; eight attempts can span about 64 minutes by backoff alone (longer with a Slack Retry-After), and replay is possible for 7 days. After that the claim is gone and the revoke runs again: D14 does not meet AC #2. A cancelled attempt also blocks the next revoke for 300 s while the key is live.
- N12 webhooks.md 3 item 6 already rules that a permanent failure dead-letters; `_record` implements it for posts, but EventHandler.handle and EventConsumer.consume return None, so a handler can only raise, which is always retried and drops retry_after (outbound-clients.md One retry point asks for it). No handler exists yet, and one consumer does (W4's, which does nothing).
- N13 A dead item replayed as TASK-37.2.2's note describes goes straight back to dead: sweep() dead-letters any item at the attempt cap, and replay does not reset attempts.
- N14 webhook_dead_lettered is WARNING; observability.md says failed work is ERROR. webhooks.md 8 asks for an alert on dead-lettered items, and only TASK-37.7 has an AC for one, long after the cutover.
- N10 bin/check_package_shape.py rejects unknown names only; `entrypoints/` and `service.py` are the generator's required entries for a feature.
- N11 A plugin with no requirement stays on in ci and local. pytest's PLUGINS__INCIDENT_RESPONSE pin merges key by key (ai_writing and webhooks are not in it), so no new pin.

## 2. Decisions
From D11-D16, unchanged: package and area, no register_requirements, the neutral notice, the transient retry rules, the key dropped once handled. Corrected by E7 and E8: the claims (D14) and 401/403/no tenant announce and finish (D15). Added or made exact:
- E1 Match (N3): any of: $.Message contains "API Key with value token=" (legacy) or "gcntfy-" (the documented key prefix). Wording changes at the sender still reach the handler instead of the fallback, and the kind is listed first (N4). Named residue: an SNS instance that does not list the kind, and a JSON-object Message, post as today.
- E2 `sensitive: true` (N5, N4): sensitive kinds are tried before an instance's other kinds, each group in the declared order (stable, in resolve_kinds), so a reordered instance cannot post a leak through another kind; no body in the fallback post for that kind; no consumer `consume` or `actions`; the stored envelope becomes {} in the write that makes the item done. A sensitive kind's templates, links and alert values may name no field (checked at boot), so content cannot post its payload. The processor decides from `first_match` once per attempt, so a suppressed or render-failed sensitive kind follows the same rule. `retry`, `dead` and `render_failed` keep the envelope (approved).
- E3 Inbox (N6): `envelope` is written only when it changed, in the same guarded update; the lost-response check compares it too.
- E4 Key: parsed by partition on the fixed markers, linear, held in a frozen value with repr off. Key name and service id come from N1's positions, only when both trailing parts are UUIDs, otherwise "unknown": a malformed key never puts its secret in the name. Any other fact (repository, type, source) that contains the key is replaced by "unknown".
- E5 Deadlines (N2): the revoke runs inside asyncio.timeout(revoke_timeout_seconds) (default 2), around a client with the same per-phase timeout and connect_retries (default 0). The Slack post has post_timeout_seconds (default 2) and rate_limit_retries=0. A test over every shipped environment file pins revoke_timeout_seconds + post_timeout_seconds below [webhooks] inline_processing_deadline_seconds. No new boot rule.
- E6 Not-found wording (N1): "not found; check the key in GC Notify", never "already revoked".
- E7 Outcomes (R1): handle and consume return OperationResult; success is done, TRANSIENT_ERROR retries with its retry_after, any other status dead-letters through `_record` as a post does; an exception stays a bug and is retried to the cap. Revoked (201) and not_found (200) succeed once announced. Transient (timeout, connection, 429, 5xx): announce once "could not be revoked, retrying" (best effort), then TRANSIENT_ERROR. Refused (401, 403, any other 4xx or status, no tenant) and unreadable (the text matches but does not parse): announce once, then the permanent status, so the item dead-letters and keeps its envelope (Q2). This replaces D15's "announce and finish" for 401, 403 and no tenant. A failed announcement returns its own classified status.
- E8 Once per confirmed outcome (R2, replaces D14's claims): the handler records named steps on the inbox item (EventContext gains `steps` and an async `record_step`, a guarded replace under the item's owner token, stored in done_targets as handler:<id>#<step>). Steps: revoked, not_found, announced.<outcome>. A retry or a replay within the item's 7 days skips what is recorded. A lost guard stops the attempt. A crash between the vendor call and its step re-executes (reliability.md), after the 35 s item lease instead of 300 s.
- E9 The handler sits in entrypoints/webhooks.py: it opens a service scope, which dependency-injection.md allows only at an entry point, then calls one service method (feature-packages.md handler discipline). W4's consumer sits in service/ because it opens no scope.
- E10 Announcement: channel resolved through ConfiguredSystems to a webhooks Destination (system, tenant, id); wording from Translator in LanguagePolicy.shared_languages; own adapter on the async write client, every value escaped last, verbatim, no unfurl, then `<!subteam^id>` as a trusted token. Values are cut at max_value_chars (default 200, at most 250) so a block cannot pass 3,000 characters after escaping. No Slack tenant or an empty channel id is a failed announcement: the item dead-letters visibly.
- E11 Settings: [notify_api_key_leak] keeps its name and both keys (configuration.md: table names do not follow module paths), and gains the four keys above in base.toml with defaults. The getter stays lru_cache, as every slice. Its two-class ownership rule forbids leaving a copy in modules/.
- E12 Withdrawn with the claims (E8): no ThreadedClaims copy.
- E13 webhook_dead_lettered is logged at ERROR (N14); the field filter is TASK-94's.

## 3. Steps (tests first in each)
Commit 1 (move, no behaviour change)
1. features/notify_key_leak/{__init__.py (docstring only), README.md, settings.py}: the class moved verbatim. Delete modules/webhooks/patterns/aws_sns_notification/settings.py. Importers: modules/webhooks/patterns/aws_sns_notification/api_key_detected.py:14, server/configuration/host_configuration.py:50. Contract (f) gains features.notify_key_leak. Tests repointed, assertions unchanged: the settings test moves to tests/unit/features/notify_key_leak/; legacy_surface/conftest.py:86; test_api_key_detected.py:7; the two lifespan/configuration-phase tests.
Commit 2 (dark)
2. Webhooks: schemas.py (`sensitive`, E2 check), domain/kinds.py (flag, order), domain/extensions.py (results, steps), service.py (_message, _features, _settle, _dead), domain/inbox.py (an emptied terminal item, step targets), store.py (E3); W4's alert consumer returns success; export the JSON Schema.
3. Feature: domain.py (report, parse, outcomes), interfaces.py (KeyRevoker, OutcomeAnnouncer), service.py, providers.py, adapters/{notify,slack}.py, entrypoints/webhooks.py, plugin.py (register_webhook_handlers, register_i18n_resources), locales en-US and fr-FR.
4. pyproject: entry point notify_key_leak = features.notify_key_leak.plugin, contract (m); config/base.toml: key under [plugins.incident_response] and the four settings. `uv sync` so the entry point is installed.
5. Content: content/webhooks/sender-kinds/api-key-detected.yaml and its example.
6. ADRs with Changes lines: webhooks.md (3 item 6 and TTL, 4 sensitive kind and runtime failure, 2 sensitive kinds first, 5a results, steps and once per confirmed outcome), security.md Webhooks, outbound-clients.md (a non-idempotent write with neither key nor read: a recorded step, re-executed only when no outcome was recorded), reliability.md (a handler's steps on the inbox item; replay resets attempts), product-scope.md table, configuration.md:111 (TASK-161 pointer to this task).

## 4. AC -> step -> test (tests/unit/features/notify_key_leak/ unless said)
- #1: 3, 4 -> test_notify_key_leak_plugin_loads.py; test_notify_key_leak_message_parse.py (well-formed, malformed, adversarial at 4,096 and 512 KiB under 0.5 s); test_notify_key_leak_revoke_adapter.py (httpx MockTransport: 201, 200, 400, 401, 403, 429, 5xx, timeout, a stalled server cut at the total bound); test_notify_key_leak_settings_load.py (E5's sum)
- #2: 3 -> test_notify_key_leak_service_outcomes.py over a recording step port (each outcome, a second attempt, a failed announcement never revoking again, retrying announced once) and tests/unit/capabilities/webhooks/test_webhooks_handler_results_steps.py over the in-memory inbox (a permanent result dead-letters at once, retry_after honoured, steps survive a retry, a replay and more than 3,600 s, a lost guard stops, an exception retries)
- #3: 2, 3 -> tests/unit/capabilities/webhooks/test_webhooks_sensitive_kind_processing.py (fallback without body, no consume and no actions, envelope {} only when done, kept in retry, dead and render_failed, guard lost, a lost response); test_notify_key_leak_secrecy.py (captured logs, raised exceptions with their chain, the Slack payload and recorded steps hold no key, across every outcome)
- #4: 5 -> the sender-kind content suites: api-key-detected added first in SNS_ORDER with its fixture; injection and oversized cases; schema rejects a field in a sensitive template; French reviewed by the human
- #5: test_webhooks_extension_point_collects.py (exists), plus the shipped kind with no handler registered fails boot naming it
- #6: 4, 6 -> make check-import-contracts, the enablement boot test; review
- #7: 1 -> make check-settings-key-ownership; the legacy pins unchanged
- Slack adapter: test_notify_key_leak_announcement_escapes.py (injection values, both languages and their order, mention present and absent, 3,000-character bound, classified errors); test_notify_key_leak_locales.py (parity)
No test patches features/ or capabilities/ internals (strict zone); Slack and Notify are faked at their clients.

## 5. Blast radius, rollback, assumptions
- Live: commit 1 changes the import path of the settings class the live legacy SNS handler and the configuration phase read; same table, env prefix and keys. A mistake fails CI (pins, import tests) or boot. Commit 2 adds four keys with defaults to the slice validated at boot, one kind file and one handler: a bad value fails boot, and the ECS circuit breaker keeps the previous revision. Deliveries: none.
- One git revert of the PR restores everything; commit 1's move has no stored state. No env name, SSM, IAM, table or terraform change; no deploy-checks run. Change notice: none (dark; the move is invisible).
- Disabling the plugin while the kind is in the content root fails boot naming the kind: intended, stated in the README.
- A1 Slack renders an explicit <!subteam^ID> in verbatim mrkdwn: the docs describe verbatim as turning off automatic parsing only, and the page does not say more. The same holds for the poster's <@U> mentions. Check on the first real announcement at TASK-37.4.3's canary.
- A2 Lane A: #1901, #1912 and #1913 edit legacy_surface/conftest.py, pyproject or base.toml; the later PR keeps both sides.
- Domain-model gate: no entity added. SenderKind gains an optional flag, default false, so existing files and stored instances stay valid; InboxItem gains no attribute, and {} is already a valid envelope. Scenarios: one kind on many instances; one delivery retried, replayed or disabled midway; the flag switched on while items are in flight (the rule reads the flag at processing, so items in flight follow it); a rolled-back revision reading an emptied item (done is terminal, never reprocessed).
- Gates: ruff, targeted tests, make check-content-schemas, check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams; then full mypy and full pytest once each under flock /tmp/sre-bot-heavy-gates.lock (known mypy baseline: 33 in 11 untouched files).

## 6. Hand-offs, if approved
- TASK-37.4.1 AC #2: list api-key-detected first (order for readers; E2 enforces it).
- TASK-37.4.2: reviewed differences gain the broader match and the not-found wording.
- TASK-37.4.3: an AC that dead-lettered items alarm before the first instance moves (the ERROR event, or TASK-94's field filter), and the runbook line for a dead leak report (check the key in GC Notify, fix, replay).
- TASK-37.6.1: replay resets attempts (N13) and covers render_failed items too; it clears no recorded step. TASK-37.7: results and steps carry onto the queue.
- TASK-94: candidate field filters for webhook_dead_lettered. TASK-147.5: its handler returns results. TASK-37.5: deletes the legacy handler. TASK-161 archived in this plan's commit.

## 7. Decisions (all approved, human, 2026-11-30)
- R1 Handler and consumer results (E7). Q2 is then settled by webhooks.md 3 item 6.
- R2 Steps on the inbox item instead of coordination claims (E8). Alternatives: a per-call record TTL on the coordination contract (a contract change, like TASK-148 for leases), or raising [coordination] record_ttl_seconds above 7 days (production, every claim).
- R3 Q3: match on the prefix (E1), with sensitive kinds tried first (E2).
- R4 Dead letters at ERROR (E13), and the 37.4.3 alarm AC.
- R5 The section 6 hand-offs, above all replay resetting attempts.
Settled by records: E5 (webhooks.md deadline), E9 (dependency-injection.md), E11 (configuration.md).

## 8. Program-scope assessment of Q2 and Q3 (2026-11-30)
- Q2. ADR: yes, webhooks.md 3 item 6 ("a permanent failure on one target dead-letters the item"); operation-result.md and outbound-clients.md say results carry status and retry_after. Conflict: D15's "announce and finish" and the handler contract (N12). Prior: TASK-37.2.2 D5 and D4 did the same for posts; TASK-145.7.9 announces each post once. Upcoming: TASK-37.6.1 replays dead items (N13), TASK-37.7 and TASK-34 bring a DLQ with an alarm, TASK-94 the filters. Gap: no rule on a secret in a dead item. The approved sensitive rule (emptied on done, kept while replayable) is Svix's delete-on-success; its cost, no redrive afterwards, is why a failure must not count as success. Retention: the 7-day TTL plus up to 7 days of point-in-time recovery; no shorter TTL for a dead sensitive item, because the key may still be live and the item is the only way to replay.
- Q3. ADR: webhooks.md 2 (declared order, first match) and 4 (an unmatched delivery posts its body) leave a leak that matches nothing, or matches another kind first, unprotected; security.md Webhooks has no rule on secrets in payloads. OWASP Webhook Security: redact secrets, do not log full bodies. GitHub asks partners for a unique prefix, which is how the key is recognised, and Notify's own lookup checks it. Prior: legacy priority 60 tried it first. Upcoming: TASK-37.6.1 and 37.8 let people reorder kinds, so a rule only in the backfill would not hold. A general secret scrubber in the fallback is not proposed: content has no regular expression, and it would be a second detection system for one sender.
- doc-1, doc-2, doc-15, doc-17, doc-18 and doc-19 decide neither (searched again for permanent and transient; doc-11 also for replay and dead-letter; doc-2 and doc-18 read in full by me, the rest through a reader agent).
- R2's records: reliability.md already says a record with its own state machine takes the conditional write through the records contract, not IdempotencyStore; TASK-37.2.2 D5 (per-target progress) is the same idea one level up. AWS Lambda durable functions checkpoint each step and return the stored result on a retry.
Practice read 2026-11-30: Temporal non-retryable errors (invalid input, authorization); Azure Service Bus (an application dead-letters explicitly, with a reason); Hookdeck DLQ guide (malformed payloads and authentication failures are permanent; replay after the fix; vendor content); OWASP Webhook Security (dead-letter and alert); Svix retention; GitHub secret scanning partner program. Not found: a standard for retention of secrets in dead letters. GitLab, by contrast, retries every 4xx.
Sources: cds-snc/notification-api app/api_key/rest.py, app/dao/api_key_dao.py, app/authentication/auth.py; GC Notify key format (documentation.notification.canada.ca/en/start.html); OWASP Logging (Data to exclude: access tokens) and Secrets Management 2.7.3; Slack formatting (user group mentions, verbatim); httpx 0.28.1 timeouts (installed). Not read: incident-management.md in full (skimmed), doc-16, the 22.x rows' task files other than 37.3, 37.4.1-37.4.3, 37.5, 37.7, 125, 161 and 162. doc-11 and doc-15 were read in full through a reader agent.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30: **implemented** (plan v2). Commit 1: the [notify_api_key_leak] settings class moved verbatim to features/notify_key_leak/settings.py; its readers (api_key_detected.py, host_configuration.py, tests) repointed, pins unchanged. Commit 2: webhooks handlers and consumers return OperationResult, steps recorded on the inbox item, the sensitive flag, sensitive kinds tried first, dead letters at ERROR; features/notify_key_leak (handler notify_key_leak.revoke), the api-key-detected kind and example; six ADRs (webhooks, reliability, security, outbound-clients, product-scope, configuration).

Deviations from plan v2: the conversation is the feature's own frozen value (system, tenant, id) rather than the webhooks Destination, whose triage flag means nothing here; max_value_chars has no upper bound because the Slack adapter cuts on the escaped text; consumers get steps too, through the same context. Size: ~580 Python LOC in the feature plus ~165 added elsewhere (exception approved, Q1).

Evidence (on 3c12bc81, before the rebase onto 8233799d): full pytest 9034 passed; full mypy 33 errors in 11 untouched files (known baseline); ruff, import contracts, settings ownership, package shape, test seams, content schemas, fake coverage and lock check pass. Both real logging pipelines (local and production) were run on an exception with a secret in a local variable: neither renders locals.

Open: AC #4, the human review of the French wording (content/webhooks/sender-kinds/api-key-detected.yaml and locales/notify_key_leak.fr-FR.yml). Assumption to check on the first real announcement at TASK-37.4.3's canary: Slack renders the user-group mention in verbatim text.

2026-11-30 (human): the French wording is approved (AC #4); no check is open, so Done ships with this PR.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-30T18:51:00Z

---

2026-11-30 (human): Q1 approved as S1 (one PR under a size exception, the settings move and the dark code as two commits). Q2 and Q3 leaning yes, with a program-scope assessment asked for. Plan v2 (section 8) is that assessment: webhooks.md 3 item 6 settles Q2, and it corrects the approved D14 (completed claims live 3,600 s, shorter than retries and replay) and D15 (announce and finish). R1-R5 await approval.

---

created: 2026-11-30T18:55:00Z

---

2026-11-30 (human): R1 to R5 approved. Plan v2 is approved; hand-offs of section 6 recorded on 37.4.1, 37.4.2, 37.4.3, 37.5, 37.6.1, 37.7, 94 and 147.5.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The Notify key-leak response is its own feature, run by the webhooks inbox through the notify_key_leak.revoke handler and the sensitive api-key-detected kind; webhook consumers and handlers return results and record steps on the inbox item, sensitive kinds are tried first and dropped once handled, dead letters log at ERROR; the [notify_api_key_leak] settings moved into the feature. Dark for deliveries. Full pytest 9034 passed; mypy 33 pre-existing in untouched files.
<!-- SECTION:FINAL_SUMMARY:END -->
