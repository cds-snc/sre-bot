---
id: TASK-37.3
title: >-
  Webhooks slice 3: sender kinds as content, the Notify revocation handler and
  the incident alert consumer (dark)
status: Done
assignee: []
created_date: 2026-07-28 18:40
updated_date: '2026-11-30T18:00:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.2.2
  - TASK-25.8
references:
  - decisions/webhooks.md
  - decisions/platform-transports.md
  - decisions/transport-slack.md
  - https://github.com/cds-snc/sre-bot/issues/1378
  - decisions/plugin-architecture.md
parent_task_id: TASK-37
priority: high
ordinal: 98000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack W layer W4, the top of the dark chain (decisions/webhooks.md as rewritten in TASK-37.1; TASK-168 research packet section 5, row 37.3, Q3, Q7 and OQ8). Ports today's per-sender Python into provisioned content and code handlers.

Scope:
- The 11 legacy sender kinds as YAML under app/content/webhooks/sender-kinds/, each with an example under app/content/examples/webhooks/sender-kinds/ (example.com, no organisation data); the webhooks/sender-kinds content kind becomes required.
- Parity tests from the TASK-36.2 fixtures, plus an injection case per kind (Slack control sequences render inert).
- Findings F-E and F-F (TASK-37.2 comment #3) become tests: matching order is declared per instance, so the os.listdir tie-break is gone; a suppress: true kind acknowledges with no post, so budget_auto_adjustment no longer answers 400.
- The Notify key-revocation handler (api_key_detected) as a registered handler in its own small owning package (candidate app/features/notify_key_leak/, OQ8), not in webhooks core and not in content: a linear regex, async httpx through the TASK-25.8 Notify contract client, run from the inbox item and keyed on the delivery id.
- The incident feature registers its alert consumer through the webhooks hookspec, contributing the triage actions (call incident, ignore) to the poster's render; the button contract is unchanged here (its value changes in TASK-37.4.3).
- CODEOWNERS: an entry per app/content/<owner>/ folder when its first content lands, with a check (TASK-37.1 plan correction C10).
- Whether the AccessRequest kind is ported or deleted follows the human evidence (packet section 6, item 3).

Out of scope: instances, routes and the cutover (TASK-37.4.x).

Size: ~200 production LOC plus 22 YAML files: a size exception on file count is requested (content files are reviewed as data).
Production: dark. No instance uses the kinds and no route is mounted.
Revert / blast radius: one revert.
Change notice: none (dark slice, packet section 7.4).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Each of the 10 legacy sender kinds other than api_key_detected is a YAML file under app/content/webhooks/sender-kinds/ with an example under app/content/examples/webhooks/sender-kinds/, and make check-content-schemas is green (check)
- [x] #2 For every TASK-36.2 fixture of those kinds the content carries every fact the fixture lists (parity test per kind)
- [x] #3 An injection case per kind: <!channel>, <@U123> and <https://x|y> in payload fields render inert (test)
- [x] #4 Matching order is declared, so the F-E tie no longer depends on os.listdir order; a suppress: true kind acknowledges with no post, replacing the F-F 400 (test)
- [x] #5 The incident feature registers an alert consumer that contributes the triage actions; webhooks core imports no feature and the button contract is unchanged (test)
- [x] #6 The slice is dark for deliveries: no instance uses the kinds and no route is mounted (review)
- [x] #7 Each kind's bot-worded templates hold en-US and fr-FR wording, the French reviewed by a human before merge; parity tests compare the en-US part (test + review)
- [x] #8 A legacy_slack_json instance that lists kinds tries them in order and passes through when none matches; a kind that names a handler never runs on an unsigned protocol (test)
- [x] #9 split, a content-authored link URL with required allowed hosts, json_path and a JSON-string SNS Message work within the existing limits, each with a boundary and an adversarial case (test)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN v2, 2026-11-30, AWAITING HUMAN APPROVAL (Q1 split approved; v2 follows the program-scope assessment in section 8). Stack W, on stack-w/task-37.3-sender-kinds above W3 (8386677a, main e929cdc2).

## 0. Size gate: trips; split proposed (S0)
Approved (human, 2026-11-30): two layers.
- W4 = TASK-37.3: engine gaps G1-G5, 10 kinds with examples, parity and injection tests, the incident alert consumer. ~300 LOC, ~15 files plus 20 YAML. Size exception on file count (content reviewed as data).
- W4b = TASK-37.3.1: features/notify_key_leak, the api_key_detected kind, the `sensitive` flag, the settings move (TASK-161 AC #2). ~380 LOC.
ACs #5, #10 and #11 move to 37.3.1; #1-#3 and #9 count 10 kinds here and 1 there. TASK-161 is archived in W4b's plan commit.

## 1. Facts found (code at 8386677a)
- F1 Content holds no regular expression and the Liquid allowlist (domain/rendering.py KEPT_FILTERS) has no `split`, so an account or region cannot be taken from an ARN. Probed: `split: ':' | slice: 4, 1 | first` gives the account in python-liquid; `date` takes epoch seconds already; null fields render empty.
- F2 Links come only from payload `url` fields (schemas.py LinkFile); legacy builds console links for cloudwatch_alarm and step_functions and has fixed links for abuse and budget.
- F3 http_aws_sns.py `_document` parses Message only when it is a JSON object. dynamodb_access senders publish a JSON-encoded string (tests/modules/.../test_dynamodb_access.py), which legacy decodes: the new text would keep its quotes and \n escapes.
- F4 service.py `_deliver` gives the legacy_slack_json protocol no kinds, so an `upptime` kind can never run on an Upptime instance, which posts {"text": ...}. TASK-37.4.1 AC #2 assumes it can.
- F5 A RenderFailed or Unmatched delivery posts the whole decoded message (fallback_body), so a leak message would be posted with its key. The neutralised field text also reaches every consumer through data.attributes.
- F6 A handler is recorded once as a whole (handler:<id>). Revoke-then-announce in one handler repeats the revoke when only the announcement fails.
- F7 The handler runs after the posts, inside the 5 s deadline: a post to each destination takes up to 2 s.
- F8 EventConsumer.actions(event, languages) has no EventContext, but event.source and event.id together name the inbox item.
- F9 No CODEOWNERS file exists; the main ruleset has require_code_owner_review false.
- F10 The WebhookExtensions boot check for unregistered handlers already exists (TASK-37.2.3), so AC #10 is a test.
- F11 The ENVIRONMENT skip that TASK-161 names is gone since TASK-25.8 ([notify.tenant] decides).

## 2. Decisions
D1 Parity (AC #2) means the TASK-36.2 facts: those pins assert identifying facts, "not as a golden layout". Each kind's en-US post must contain every fact its fixture lists and be matched by that kind. Free-text senders (auto_mitigation, iam_user, dynamodb_access, budget_notification, Blazer text) show the sender's text whole in `details`, under bot wording; no text is parsed (webhooks.md: text that needs parsing is a decoder or a handler). Named differences in section 5.
D2 G1: add `split` to KEPT_FILTERS. It is a plain str.split, linear, over a value already capped at 4 KiB. One exception: python-liquid splits on a regex when the separator is a single space; a test pins linear time on a 4 KiB run of spaces. Adversarial case in test_webhooks_interpret_adversarial_body.py. Amends webhooks.md Engines.
D3 G2: LinkFile gains `url`, a Liquid template, as the alternative to `field` (exactly one). The rendered text goes through normalise_https_url and `allowed_hosts` is required with it, so payload text can only fill a path, query or fragment of a named host. Used by cloudwatch_alarm, step_functions, abuse_notification and budget_notification. OWASP Unvalidated Redirects: the host comes from content, never the payload.
D4 G3: the SNS decoder unwraps a Message that is a JSON string literal into its text (loads_strict, one level), so "a text Message stays text" holds for both forms. Clarifies webhooks.md 2.
D5 G4: no new protocol (v1's legacy_text is withdrawn: webhooks.md burns the unsigned tier down). An instance on legacy_slack_json that lists sender kinds tries them first, in its declared order; no match, or no kinds, is the passthrough as today. The protocol is still the declared one, so nothing is guessed. A kind that names a handler is skipped and reported on an unsigned protocol: a secret-URL sender must never start a handler (OWASP Webhook Security: verify before acting). ~15 LOC in service.py. TASK-37.4.1 AC #2 then works as written; TASK-48 burns both down.
D5b G5: FieldFile gains `json_path`, a second singular path applied to a string field decoded with loads_strict under the same size and depth limits, so step_functions keeps the account, change reason and requester (Message.Input is JSON in a string). Showing Input whole would post more than legacy does.
D6 `webhooks/sender-kinds` stays optional here. `required=True` changes boot and moves to TASK-37.4.2 (the PR that mounts the route), per doc-2: boot semantics ship alone. Files present are still validated at boot.
D7 budget_auto_adjustment: suppress: true, no handler (F-F). The inbox item and webhook_received log replace legacy's info log, which wrote the raw message.
D8 Alert consumer: features/incident/response/alert_consumer.py, registered by register_webhook_consumers in plugin.py; event_types {alert}; `consume` does nothing. Actions incident.response.alert_call and incident.response.alert_ignore, value "<instance_ref>:<delivery id>", labels from the incident_response catalogue (en, fr). No listener is added: the legacy attachment buttons and callback id are untouched (AC #6). TASK-37.4.3 adds the listeners with the value change (hand-off).
D9 CODEOWNERS leaves this task (human: owners are not defined yet; other teams to consult). It also names this organisation's teams, so it belongs with the content that TASK-170 moves out of this repository. Until owners exist, the existing one-approval rule reviews content. Proposed home and ADR wording: section 8, Q4.
D10 AccessRequest is not ported or deleted here: it is not one of the 11 kinds and the evidence (packet section 6, item 3) has not arrived. Moves to TASK-37.4.1, which records that evidence.
For W4b (planned in full on TASK-37.3.1):
D11 Package features/notify_key_leak/ (a top-level feature, contract (f)), product area incident response (a security response that mentions on-call; `webhooks` already sits there), key [plugins.incident_response] notify_key_leak. So AC #11 keeps the webhooks key where it is. No register_requirements: a kind naming its handler must not fail boot in local and ci, which configure no Notify tenant.
D12 The kind is a `notification` with static wording and one optional field, message. It posts "a Notify API key was reported leaked" to the instance's destinations without repository, key name or outcome; the handler posts the outcome with the on-call mention to [notify_api_key_leak] channel_id. No engine change to suppress is needed (TASK-37.2.2 hand-off (b)).
D13 (gap, section 8 Q5) The leaked key is dropped once handled, not sealed. A kind flag `sensitive: true`: the fallback posts no body, consumers are not called (only the handler), and the stored envelope becomes {} when the item reaches done; it is kept while the item can still be retried or replayed. Sealing would need TASK-197.2 (row 22.12b), two rows after the cutover, to protect a key that is revoked. Point-in-time recovery still holds it for up to 7 days. TASK-37.7 carries the flag onto the queue. Shadow results (TASK-37.4.2) hold digests only and run no handler.
D14 Once per delivery: IdempotencyStore claims (FAIL_CLOSED), as features/incident/response/adapters/claims.py. Key notify_key_leak:<instance_ref>:<delivery id>: claim, revoke, complete with the outcome; a completed claim skips the revoke. A second claim per outcome guards the announcement, so a failed announcement never revokes again. A timeout or 5xx releases the claim and raises, so the inbox retries. A cancelled attempt leaves the claim to expire (300 s) and the next one re-executes, as reliability.md Idempotency already rules (an expired IN_PROGRESS claim is taken over). AC #5's "once" therefore means: once per confirmed outcome; webhooks.md is corrected to say so.
D15 Notify client: build_notify_client(timeout_seconds=[notify_api_key_leak] revoke_timeout_seconds, default 2; connect_retries default 0), both typed settings. A first failure announces "could not be revoked, retrying"; 401, 403 and no tenant announce and finish. Errors are re-raised without the request body, and no log or exception carries the key.
D16 The key is found by string operations (partition on the fixed markers), linear, with an adversarial test at the field cap.

## 3. Steps, W4 (tests first in each)
1. G1-G3: domain/rendering.py, schemas.py, domain/kinds.py, entrypoints/http_aws_sns.py; export-content-schemas.
2. G4, G5: service.py (kinds on legacy_slack_json, no handler on an unsigned protocol), schemas.py and extraction.py (json_path).
3. app/content/webhooks/sender-kinds/*.yaml: dynamodb_access, step_functions, cloudwatch_alarm, abuse_notification, blazer_check, budget_notification, auto_mitigation, iam_user, budget_auto_adjustment, upptime; the same under app/content/examples/ with example.com values.
4. Alert consumer (D8), its two locale keys in en-US and fr-FR.
5. ADRs in the same PR, each with a Changes line: webhooks.md (2, 4 Engines and Links, 5a passthrough), provisioned-content.md (CODEOWNERS tolerated).

## 4. AC -> test (tests/unit/capabilities/webhooks/ unless said)
- #1 test_webhooks_sender_kind_files_load.py; make check-content-schemas
- #2 test_webhooks_sender_kind_parity.py: the NOTIFICATIONS fixtures moved to a shared module both suites import, matched through decode, interpret and the Slack layout; plus Upptime states
- #3 test_webhooks_sender_kind_injection.py: one case per kind, asserted on the posted blocks
- #4 test_webhooks_sender_kind_order.py: order follows the instance list; budget_auto_adjustment suppressed and the item done
- #6 tests/unit/features/incident/response/test_incident_alert_consumer_actions.py; import contracts; the alert-button pin unchanged
- #7 leaves this task (section 8 Q4)
- #8 test_webhooks_ingest_stays_dark.py
- D5 test_webhooks_legacy_protocol_kinds.py: a kind matches, no match passes through, a handler kind is skipped
- #9 the model already requires both languages; French reviewed by the human on the PR
- #5, #10, #11 -> TASK-37.3.1
- Enabling: split, link url, JSON-string Message (unit, boundary and adversarial in the existing suites)

## 5. Named differences from legacy (for the shadow run, TASK-37.4.2)
auto_mitigation, iam_user and dynamodb_access show the sender's text instead of a composed sentence; a fixed header replaces Blazer's and Upptime's per-state text only where a template cannot choose it; Blazer text links are shown as text, not links, and its own escapes appear literally; budget and IAM text inside a JSON object Message no longer matches (legacy searched the raw text); unmatched SNS messages post the fallback instead of an ops message.

## 6. Blast radius, rollback, assumptions
- Boot: 10 content files load and validate at startup (the kind stays optional); a bad file stops the new task at boot, although make check-content-schemas runs the same loader in CI, and the ECS circuit breaker keeps the old one. Deliveries: none, no route is mounted. One git revert restores both. No env name, SSM, IAM, terraform or table change; no deploy-checks run. Change notice: none (dark).
- A1 The image includes app/content (Dockerfile COPY; .dockerignore excludes *.md only): verify by building the image at implementation and loading the kinds in it.
- A2 Lane A's #1901 and its stack edit features/incident/response/plugin.py, locales and pyproject.toml: the later PR keeps both sides.
- A3 Cloud facts (ARN shapes) come from the fixtures; real deliveries are compared in the shadow run.
- Domain-model gate: no entity added. SenderKind gains a link form (W4) and `sensitive` (W4b), both optional with defaults, so stored instances and existing files stay valid.
- Gates: ruff, targeted tests, make check-content-schemas, check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams; then full mypy and full pytest once each under flock /tmp/sre-bot-heavy-gates.lock.

## 7. Questions for approval
Settled by records, no ruling needed: Q3 parity by facts (migration.md step 2, TASK-36.2 OQ2); Q7 re-execution (reliability.md Idempotency). Open: Q2 (D5), Q4 (section 8), Q5 (D13), Q6 (D12). Engine additions G1, G2 and G5 are additions under migration.md step 4 and need the approval of this plan.

## 8. Program-scope assessment (2026-11-30)
Read: the ADRs (two surveys plus the lines cited), doc-1, doc-2, doc-11 (Lane B rows; the rest by keyword), doc-15, doc-17, doc-18, doc-19, prior and upcoming tasks. doc-1, doc-2, doc-15, doc-17 and doc-19 decide none of these; doc-2's boot rule drives D6.
- Q2 Upptime. ADR: webhooks.md 2 closes the protocol set and names Upptime a sender kind; 5a makes legacy_slack_json passthrough only. Conflict with TASK-37.4.1 AC #2. Upcoming: TASK-48 and TASK-194 move GitHub Actions senders to an API identity. Fix: webhooks.md 5a and 2 say kinds may run on legacy_slack_json and no handler runs on an unsigned protocol.
- Q3. Settled: facts, not layout. AC #2 "the same message" is reworded to "the facts of". Gaps, fixed in webhooks.md 4: `split`, a content-authored link URL (Grafana IRM templates a source link the same way), json_path. Clarified: JSON-string Message.
- Q4. ADR: provisioned-content.md asks for an entry per directory as a review check, and a Migration line gives it to TASK-37.3; no ADR or task consults other teams. Upcoming: TASK-170 (unscheduled) moves the content; TASK-165.8 is the first kind with team folders. Fix: new task TASK-203 "Content ownership: agree owners per content directory with the teams, then CODEOWNERS and its check", blocking TASK-165.8 and noted on TASK-170; provisioned-content.md Migration tolerates no CODEOWNERS until it. CODEOWNERS only requests review unless the ruleset requires it, so the agreement also decides which.
- Q5. Gap: no ADR covers a secret inside an envelope, emptying one, or general retention (deployment.md records that). Field encryption (TASK-197.2) covers managed records. webhooks.md 3 (envelope kept to TTL) and 4 (fallback posts the decoded text) conflict with it. Practice: OWASP Secrets Management 2.7.3 (revoke), OWASP Logging (no tokens), Svix deletes payloads on successful delivery as an option. Fix: webhooks.md 3 and 4 and security.md Webhooks add the sensitive kind.
- Q6. ADR: platform-entrypoints.md allows a capability or a feature's Path B adapter; capabilities are not built speculatively and TASK-125 (notifications) has access as its first consumer. So a Slack adapter in the feature, with the channel resolved to a system, tenant and id (workplace-systems.md rule 4) from the kept [notify_api_key_leak] table; wording is MultilingualText. Note on TASK-125: this is a later consumer. Conflict: the TASK-36.2 leak pin asserts both channels get equal blocks, so D12 is a named change of kind (b) and TASK-37.4.3 edits that pin. TASK-162 names this response an organisation plugin, so it stays a separate top-level package.
- Q7. Answered by reliability.md Idempotency. outbound-clients.md's read-before-resend rule is about optimistic concurrency; Notify has no read endpoint in the bot's client. Fix: one line there for a non-idempotent vendor write with neither key nor read.
- Area. product-scope.md Checks: the new package joins its table in W4b (incident response). An optional vendor declares no requirement (feature-packages.md).
Sources: OWASP Webhook Security, Secrets Management, Logging; Svix Payload Retention; Grafana IRM templates; GitHub About code owners. Not found: an official source for Upptime's payload (the fixture is used) or for how teams should agree ownership.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-27 (TASK-37.2.2 implementation, hand-offs): (a) SNS kinds match the decoded document: the signed fields (Type, MessageId, TopicArn, Subject, Timestamp) with Message parsed when it is a strict JSON object, so paths read $.Message.<field>; a text Message stays a string (decisions/webhooks.md 2). (b) A kind with suppress: true yields no event, so neither consumers nor its handler run (interpret returns Suppressed with no event): decide at planning how the Notify revocation kind runs its handler without posting (for example no destinations on its instance, or a suppress that still hands the event to the handler). (c) Consumers and handlers receive the event rendered in the instance languages (LanguagePolicy.reply_languages(None)); each destination's post is rendered in that destination's shared languages. (d) Each consume and handler call is recorded on the inbox item, so a retry never repeats a finished one; an exception is retried by the inbox.

2026-11-30 (planning, hand-offs from doc-11): from TASK-25.8, the Notify handler builds its client with build_notify_client's timeout_seconds and connect_retries under [webhooks] inline_processing_deadline_seconds, acts once per delivery id and never logs the key; TASK-161 is absorbed (AC #2, the [notify_api_key_leak] settings class) and archived as superseded. From TASK-37.2.4, planning decides seal or drop for the leaked key (plan D13). Hand-offs this plan makes, if approved: TASK-37.4.1 gives Upptime instances legacy_text and takes the AccessRequest evidence (D5, D10); TASK-37.4.3 adds the listeners for the incident.response.alert_* actions (D8); TASK-37.4.2's reviewed differences start from plan section 5.

2026-11-30 (plan v2): the hand-off above naming legacy_text is superseded: Upptime instances stay on legacy_slack_json with the upptime kind (plan D5).

2026-11-30: **implemented** (plan v2). ~190 production LOC in 14 files, 20 YAML files. Files: domain/rendering.py (split, link url templates), extraction.py and kinds.py (json_path), schemas.py, service.py (kinds on legacy_slack_json, no handler on an unsigned protocol), http_aws_sns.py (JSON-string Message), features/incident/response/service/alert_triage.py (under service/: the layout table has no consumer module name), locales, content/webhooks/sender-kinds and examples. Deviations: split is our own plain filter (python-liquid's runs a regex on a space and returns markup); every interpolation in the content is truncated, because an oversized value otherwise exceeds the render cap and falls back (test over every kind). Further named difference for the shadow run: IP addresses are no longer turned into geolocate links for kinds (the legacy route did; forwarded Slack JSON is not affected here). Evidence: ruff clean; make check-import-contracts (16 kept), check-package-shape, check-test-seams, check-settings-key-ownership, check-content-schemas pass; full mypy 33 errors in 11 untouched files (pre-existing); full pytest 8904 passed, run on main e929cdc2 before the rebase onto 91ccc343. Image: COPY app/ with only *.md excluded, so content ships (Dockerfile:16). Open: AC #7, the human review of the French wording.

2026-11-30 (human): the French wording is approved (AC #7); no check is open, so Done ships with this PR.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-09-10 16:18

---

ARCHITECTURE CONSTRAINT ADDED 2026-09-10 (human-directed). Chat platforms are split by direction (decisions/platform-entrypoints.md, Draft):
- Entry point: SDK runtime and connection lifecycle, verification, dispatch and in-request replies. Goes to app/server/<platform>/, beside HTTP.
- Handler contract: typed request/response models, argument parser, OperationResult renderer, in-request reply Protocol and registrar Protocol. Goes to app/infrastructure/<platform>/, with no runtime and no I/O.
- Messaging people or channels outside a request: goes to a capability package (decisions/capability-packages.md, Draft) or a Path B adapter.
- Web API client and classify_<platform>_error: app/integrations/<platform>/ (unchanged).

Features never receive SDK runtime objects such as the Bolt App. Do not move a runtime into app/infrastructure/<platform>/ in the meantime, so it moves only once.

The OperationResult renderer is part of the Slack handler contract and stays importable from app/infrastructure/slack/. Posting outside a request belongs to a capability package or a Path B adapter, not to a SlackService in the contract.

---

created: 2026-11-25T20:50:00Z

---

2026-11-25 re-cut (TASK-168, human-approved; TASK-37.1 plan corrections C6-C10). Old title "Webhooks slice 3: transport-neutral intent + Slack renderer". Old ACs, verbatim (short), and where each intent now lives:
- #1 "The webhooks capability core imports no slack_sdk/WebClient and constructs no Block Kit; Slack shapes exist only behind the transport renderer" -> TASK-37.2.1 AC #1 (no slack_sdk in the core) and AC #6 (the Slack poster adapter).
- #2 "The interpret stage emits transport-neutral intents; the Slack renderer is the only place intents become Slack messages" -> TASK-37.2.1 AC #2 (InboundEvent) and AC #9 (consumers by event type).
- #3 "The os.listdir/importlib pattern-handler registries are deleted" -> the walk is replaced by content in this task and deleted in TASK-37.5 AC #1.
- #4 "Incident-button behaviour is expressed as an intent/target attribute, not a hook_type magic-string branch in the route" -> this task's new AC #6 (the incident alert consumer) and TASK-37.4.3 AC #6 (the button value).
- #5 "Message output for existing SNS notification types is unchanged: TASK-36 smoke tests pass before and after" -> this task's new AC #2 (parity per kind) and TASK-37.4.3 AC #8.
Old dependencies: TASK-37.2 (now the coordinator; this task waits on its last child TASK-37.2.2) and TASK-26.1 (Done) dropped; TASK-25.8 added (Notify: the revocation handler calls the contract client). Comment #1 (the platform-entrypoints split) still applies: posting outside a request lives in the capability's adapter. Nothing is archived.

---

created: 2026-11-25T20:54:00Z

---

Carried from TASK-168 comment #4 (2026-11-25, human, TASK-193 approved): bot-authored wording (headers, buttons, titles the bot writes) is MultilingualText from LanguagePolicy; sender-supplied alert content (AWS, other senders) keeps its source language, placed once (decisions/languages.md). Applies to the incident alert consumer's triage actions and any bot-authored wording in the sender-kind templates.

---

created: 2026-11-26T13:19:00Z

---

2026-11-26 (TASK-37.2.1 planning, human-approved P2 and P5).
- P2: each kind's bot wording (title, summary, link labels) is one Liquid template per supported language (en-US and fr-FR), required by the kind's model; the French wording of the 11 kinds needs a human review before merge; parity tests compare the en-US part with the legacy English output; sender text goes in details, once.
- P5: OQ8 names the Notify key-revocation package's product area; if it is not incident response, the webhooks enablement key moves from [plugins.incident_response] to [plugins.shared] in this task (plugins.md 2026-11-06).
- The boot check that a kind's handler: id was registered by a plugin lands here, with the first handler (TASK-37.2.3 collects handlers).

---

created: 2026-11-30T17:07:00Z

---

2026-11-30 (human: Q1 split approved; CODEOWNERS owners not defined yet, other teams to consult). Proposed AC changes, awaiting approval with plan v2: #1 drop 'the kind is required' (moves to TASK-37.4.2); #2 reworded to 'the content carries every fact the TASK-36.2 fixture lists'; #5, #10, #11 move to TASK-37.3.1; #7 moves to a new task (proposed TASK-203). Proposed on other tasks: 37.4.1 AC #2 unchanged (D5), takes the AccessRequest evidence; 37.4.2 gains required=True; 37.4.3 gains the alert-action listeners and the leak-pin edit; 37.7 carries the sensitive flag; 125 and 170 notes; 165.8 depends on TASK-203.

---

created: 2026-11-30T17:15:00Z

---

2026-11-30 (human): plan v2 and Q2, Q4, Q5, Q6 approved. AC changes applied: old #5, #10 and #11 moved to TASK-37.3.1; old #7 (CODEOWNERS) to TASK-203; #1 drops 'the kind is required' (TASK-37.4.2); #2 reworded to facts (migration.md step 2); the last two ACs cover the approved engine additions.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ten legacy sender kinds as content with examples, parity, injection and oversized-text tests; engine additions (split, content link URLs, json_path, JSON-string SNS Message, kinds on legacy_slack_json with no handler on an unsigned protocol); the incident alert consumer. Dark for deliveries; content loads at boot. The Notify handler is TASK-37.3.1 and CODEOWNERS is TASK-203. Full pytest 8904 passed; mypy 33 pre-existing in untouched files.
<!-- SECTION:FINAL_SUMMARY:END -->
