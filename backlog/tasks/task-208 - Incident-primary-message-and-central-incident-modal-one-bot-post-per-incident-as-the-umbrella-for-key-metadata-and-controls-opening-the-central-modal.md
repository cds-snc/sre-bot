---
id: TASK-208
title: >-
  Incident primary message: one card per incident conversation, updated in
  place, bilingual, with a Details button opening the central modal
status: Done
assignee: []
created_date: 2026-10-07 15:17
updated_date: '2026-12-17T15:17:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-207
references:
  - decisions/incident-management.md
  - decisions/languages.md
  - decisions/transport-slack.md
  - decisions/i18n.md
  - app/features/incident/response/service/declare.py
  - app/features/incident/response/entrypoints/slack_declare_texts.py
priority: medium
type: feature
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
PROBLEM
A new incident channel opens with a stack of separate bot posts, and every later field change adds another. Declare (app/features/incident/response/service/declare.py, set-up step) posts the report link, the Meet link, the severity warning, the source alert, "on-call unavailable" and the next steps as separate top-level messages, each in every configured language. The next-steps post alone lists eight commands plus a "Quick actions" block (incident_response locales, declare.post.next_steps). Status, roles and close notices (TASK-145.8.4, TASK-145.8.9) add more top-level "@user updated ..." posts. The incident's current state is spread over the top of the channel and readers have to scroll to rebuild it.

DIRECTION (decisions/incident-management.md, "The incident's primary message and central modal")
The bot's first post in an incident conversation becomes the incident's primary message, or card. It carries the key metadata and the user controls and is kept current by editing it in place (chat.update). Its main control opens the central incident modal (today's /sre incident show, TASK-145.8.3), which gathers the incident's controls, status updates among them (DRAFT-7 / TASK-140), and is meant to match a later Backstage view. Specific commands stay as direct ways in. This task turns that direction into a decision and delivers it.

DECISIONS (human)
1. (2026-12-10) Promoted from DRAFT-11 and queued in doc-11 as row 18.L14, after 18.L13 (TASK-207 declare speed), which reorders the same declare posts.
2. (2026-12-10) FR/EN: a compact bilingual card, with no change to decisions/languages.md. Labels the bot writes carry every configured language ("Statut / Status"; Slack's 75-character button cap still fits both short words). Text people write (title, summary) appears once, in its source language. The prose the bot writes (guidance) leaves the card and sits behind one "Details / Détails" button that opens the central modal in the clicker's language (views follow the user's language, languages.md). Rejected: a first-language-only card with a button for the second language, which would need a languages.md amendment, and an ephemeral "show in French" reply, which can't be edited and disappears.
3. (2026-12-10) History: change notices move into the card's thread. The card always shows the current state, and the thread keeps who changed what and when.
4. (2026-12-10, Q1) The card is pinned (pins.add, Tier 2, bot scope pins:write). Adding the scope is a human step in the Slack app config, followed by a reinstall, until TASK-209 puts the manifest in the repo. A failed pin is logged and never fails declare.
5. (2026-12-10, Q3) The severity warning and the source alert are card sections: everything critical to know when joining the channel is visible at a glance, without scrolling or opening a thread.
6. (2026-12-10, Q4) Card content: title; severity and status shown; roles shown, with direct buttons to change them; the Meet and the report as link buttons (no full URLs); the source alert and severity warning sections; Details / Détails. The next-steps command list and the "Quick actions" block are removed. Key actions become buttons, and the full command list stays one context line away (/sre incident help). The exact field and button set is finalised at planning within the 50-block budget.
7. (2026-12-10, Q5) Bookmarks and the channel canvas were earlier attempts at surfacing resources. They are reassessed at planning against the card: keep, drop, or reduce each, with the reason recorded. Recommendation: keep the report and Meet bookmarks (Slack's channel header bar, always visible) and drop the canvas unless it gets content the card can't hold (incident.io keeps a canvas tab for long detail).

DOMAIN-MODEL GATE, Q2: where the card's message reference lives (proposed 2026-12-10, awaiting approval at /plan-task)
Assessment against the ADRs and the open docs (doc-11, doc-15, doc-1, doc-2, stacks):
- No ADR decides where the bot stores a reference to a message it keeps editing. That is a gap. What exists: incident-management.md:36 (an incident has zero or more bindings, at most one active primary; a conversation has at most one active incident), :46 (references are system/tenant/id maps; source_alert is the only message map on the record), :91 (the direction); workplace-systems.md rule 4 (never a bare vendor id) and rule 5 (projections are derived and rebuildable from the records); platform-transports.md (outbound messages are intents rendered by adapters, no persistence rule).
- Prior decisions: TASK-145.7.1 and 145.7.3 (Done) make bindings child records, one per working surface, never deleted, archived_at on replacement; TASK-145.7.7 (Done) keeps non-primary bindings off the incident record. No task stores a posted message's ts: declare's _once completes the idempotency claim with {"posted": True} only (declare.py:596-604), and the webhooks poster returns the ts without keeping it (TASK-37.2.3, 37.3).
- Upcoming tasks touching the same lifecycle: TASK-165.11 (rebind the primary, To Do), TASK-165.5 (workstreams, child incidents with zero or more bindings, To Do), TASK-189 (closing UX, archiving each conversation, To Do), TASK-140 (status updates never reach the channel, To Do).
Cardinality matrix (scenarios -> cards):
- API-only incident, no chat: 0 bindings -> 0 cards.
- Ordinary incident: 1 primary binding -> 1 card.
- Incident with a secondary conversation (war room, security side channel): 1 primary + n secondary -> 1 + n cards, one per conversation.
- Rebind (TASK-165.11): the old binding is archived -> its card is rendered final ("moved to #new") and frozen; the new primary binding gets a new card.
- Coordinated parent/child (doc-15, TASK-165.5): each incident has its own bindings and cards; one conversation never holds two incidents' cards (fails closed).
- Open legacy incident created before this ships: the binding has no card -> posted on the next change, or by a leased backfill.
- Teams later: the same model, MessageReference.system = teams (Teams also requires caching the activity id from the original post to update it, learn.microsoft.com "Update and delete bot messages").
Options:
A. A card MessageReference on the Incident record. Rejected: it holds one card where the domain allows one per conversation, rebind must move it inside the record's guarded update, and every repost bumps the record version that other writers race on.
B. (recommended) An optional card MessageReference on IncidentBinding. The card lives in the conversation the binding names, so it shares the binding's lifecycle, cardinality and visibility. Old binding items parse with no card. A guarded conditional update sets it, with no extra table or IAM. Recovery after an uncertain post mirrors the conversation-name rule (3): find the bot's own card through Slack message metadata (event_type incident_card, payload incident_id) before reposting.
C. A separate projection-reference store (one item per surface). Rejected for now: a new table, terraform and IAM for one consumer (workplace-systems.md rule 2's second-consumer test). Revisit if the list row or webhook alerts need stored references too.
ADR fix proposed (slice 1): incident-management.md replaces the direction with a decision. The card is a projection of the record (workplace-systems rule 5), one per bound conversation, with its MessageReference stored on that binding (rule 4). An archived binding's card is rendered final. An uncertain post is recovered by finding the bot's own card before reposting. Notices go in the card's thread, and the card is pinned. Dated Changes line. No platform-wide rule until a second consumer appears.
Scope cascade, applied only after approval: TASK-165.11 gains "render the old card final and post a card in the new primary"; TASK-189 gains "the card's closed rendering"; TASK-165.5 gains "a child's conversations carry the child's card"; TASK-140 needs no change (the card shows the status field, not public update text).
Edge cases for the plan's tests: a secondary binding in a wider-audience conversation must not show more than that conversation may see (relates to the privacy flag, DRAFT-14); a card deleted by a person is reposted; two changes at once converge on the newest record; a binding archived mid-render is not updated.

RESEARCH (2026-12-10)
- Slack messages can't show different content to each viewer; only views (modals, Home) follow the viewer. Ephemeral messages can't be updated with chat.update and are never returned by the API (docs.slack.dev/messaging, docs.slack.dev/reference/methods/chat.update).
- Limits: 50 blocks per message, 3000 characters per section text, 10 fields per section (2000 characters each), block_id up to 255 characters and new on each update of a message (docs.slack.dev/block-kit, docs.slack.dev/reference/block-kit/blocks/section-block). chat.update is Tier 3 (50+ per minute); pins.add is Tier 2 and needs pins:write.
- Message metadata (event_type plus event_payload) lets the app find its own messages later (docs.slack.dev/messaging/message-metadata).
- Vendor practice: incident.io posts one short summary message that it keeps current by editing, with the progress detail in its thread and the long detail in a canvas pinned as a channel tab (docs.incident.io/investigations/incident-channel-experience; incident.io changelog "Summary and update guidance").
- GC official languages: the TBS Directive on Official Languages for People Management 6.1.1 requires work systems to let users get information in the official language they choose. A bilingual card plus a modal in the user's language meets this, and the card keeps both languages visible with equal prominence (Federal Identity Program, as already cited in languages.md).

DESIGN CONSTRAINTS FOR PLANNING
- The card is a projection of the record. Every change rebuilds the whole card from the current record and replaces it, never patching the previous blocks, the same way the list row is rebuilt (TASK-145.12). Concurrent edits converge on the newest record, and a re-run is idempotent.
- A card that is gone (deleted, or its channel archived) is reposted and its reference replaced. TASK-151 classifies "gone" errors.
- Posting the card is a one-time message claimed through the IdempotencyStore, like today's declare posts. Updates are not claimed, because a re-render is safe.
- Platform-neutral: the card's content model lives in the service; Block Kit rendering lives in the Slack entrypoint or adapter. A Teams adapter would render the same model as one Adaptive Card.
- Rolls out behind a flag in the incident settings slice, off by default, switched on per environment through a reviewed change (configuration.md). With the flag off, the separate posts stay as they are. The old posts are deleted after the flip has held.

SIZE GATE
A coordinator. It exceeds one PR (ADR change, a binding field, a renderer, declare, the status/roles/close notices, the modal entry point, the pin, the flag). /plan-task splits it into subtasks, each one PR from main. Suggested slices: (1) the ADR decision and the binding's card reference with its guarded update; (2) the card model and Slack renderer, with declare posting and pinning the card behind the flag; (3) refresh the card and thread the notices on status, severity, roles and close; (4) the role, status and Details / Détails buttons; then the flag flip, deleting the old posts, and the bookmark/canvas outcome of decision 7.

COORDINATION
- TASK-207 (18.L13) reorders the declare steps and posts; this task starts after its slices merge.
- TASK-209 (Slack app manifest as code) can add pins:write through the repo; until it lands, the scope is a human step.
- TASK-145.8.3 (show / update modal), TASK-145.8.4 (status channel message), TASK-145.8.5 (roles), TASK-145.8.9 (bilingual notices): their posts fold into the card and its thread; re-ground at pickup.
- DRAFT-7 / TASK-140 (status updates in the central modal); TASK-151 (gone views and messages); doc-15 TASK-165.5, 165.11 and TASK-189 (the cascade above).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 decisions/incident-management.md turns 'The incident's primary message and central modal (direction)' into a decision with a dated Changes line: one card per bound conversation, rebuilt from the record, change notices in its thread, a Details / Détails control opening the central modal; languages.md unchanged and cited
- [x] #2 Behind the flag, declare posts one card in the new conversation in place of the report, Meet, severity, source-alert, on-call-unavailable and next-steps posts; a re-run with the same idempotency key posts no second card
- [x] #3 Each status, severity, role and close change rebuilds the whole card from the current record by chat.update with new block_ids and posts its notice as a reply in the card's thread; a test shows two concurrent changes converge on the newest record
- [x] #4 The card's bot-written labels carry every configured language via MultilingualText, people-written text appears once, and the card stays within Slack's 50-block and 3000-character limits with a test at the worst case (every field and role set, longest catalogue strings)
- [x] #5 The Details / Détails button opens the central incident modal in the clicker's language
- [x] #6 With the flag off, users see today's separate posts unchanged; the flag flip and deleting the old posts are tracked as their own subtask
- [x] #7 ruff, mypy, the make checks and pytest tests --ignore=tests/smoke pass for each slice, with output recorded in the notes
- [x] #8 The card's MessageReference is stored where the approved domain-model gate decided (proposed: on the IncidentBinding, by a guarded update); an uncertain post is recovered by finding the bot's own card before reposting, and a card that is gone is reposted and its reference replaced
- [x] #9 The card is pinned after it is posted; a failed pin (including a missing pins:write scope) is logged and does not fail declare
- [x] #10 The card shows the title, severity, status, roles, the source alert and severity warning sections, and link buttons for the Meet and the report; the next-steps command list and Quick actions block are gone, with /sre incident help one context line away
- [x] #11 The bookmark and channel-canvas outcome (keep, drop or reduce each) is decided at planning and delivered with the reason recorded
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN v3, APPROVED 2026-12-15 (human): v2 as assessed at program scope, without the reconcile job (human: 'no backfill/reconcile job is fine, we'll improve moving forward'). Planned in Lane B during the holiday pause against origin/main be83c61a. Subtasks TASK-208.1 to 208.6, one PR each from main, in order.

RE-GROUNDING (origin/main)
- 18.L13 complete: TASK-207.1-207.4 Done (TASK-207 stays In Progress for its own AC #10 figures, which do not block).
- declare.py: early phase (announcement via _once("announcement"), declarer and group invite), then later(): gathers (on-call, report copy, video call, _set_up = topic, purpose, create_canvas), reference writes, gathers (fill report, invite on-call), then _posts() 608-636 in order: report bookmark + post (guarded by _new_report), Meet bookmark + post (_new_video_call), _once("severity_warning") (any rated severity), _once("source_alert") (bookmark + post), _once("on_call_unavailable"), _once("next_steps"). _once key incident:declare_message:{incident_id}:{kind}, completes {"posted": True}. No pin anywhere.
- slack_declare_texts.py (SlackDeclareTexts, DeclareTexts protocol): MultilingualText.of(shared languages, _t(...)) for posts; primary language for topic, purpose, canvas, bookmark titles. Canvas text is a blank "Incident Canvas, start typing" placeholder.
- Bindings: IncidentBinding (core/domain.py:411) frozen dataclass, no card field; MessageReference (domain.py:253: system, tenant, conversation_id, message_id, url). Bindings table: partition incident_id, sort binding_key <kind>#<system>#<tenant>#<vendor_id>, by_conversation GSI. parse_binding_item (core/adapters/binding_items.py) ignores unknown attributes, so a new attribute is revert-safe. No store method lists bindings by incident and no writer sets archived_at yet (TASK-165.11 will). Guarded-write precedents: _guarded_write, replace_reference (compare-and-set on vendor_id), attach_conversation (put_if_not_exists).
- Notices that fold into the card's thread, all top-level posts to incident.conversation today: status (service/status.py channel_stage), severity and fields (service/fields.py), roles (service/roles.py _announce, one post per role), archive/close (service/archive.py). The show modal and update modal exist (TASK-145.8.3 code merged; the task's In Progress is not a blocker).
- Port gaps: IncidentConversation (core/api.py:321) has post() returning MessageReference, but no update, no thread reply, no message metadata, no pin, no find-own-message. SlackReplySender.update_message exists (entrypoint flows only).
- Settings: [incident_response] (response/settings.py:47) has no bool flag; [incident_core] dev_conversation_names is the bool precedent.
- Gone errors: integrations/slack classifies not_found_errors (message_not_found, channel_not_found) as NOT_FOUND and not_writable_errors (is_archived, ...) as CONVERSATION_NOT_WRITABLE in the core adapter. TASK-151 (To Do) generalises gone views and messages.
- Block Kit builders live in entrypoints (slack_show_views.py, slack_declare_views.py); services pass content models, entrypoint renderers implement a protocol (DeclareTexts precedent).

PROGRAM-SCOPE DECISIONS (proposed, each with its reason)
D1 (Q2, domain-model gate): option B. IncidentBinding gains card: MessageReference | None, stored as a map attribute "card" (system, tenant, conversation_id, message_id, url hint) on the binding item (workplace-systems.md rule 4). Written only by IncidentStore.set_binding_card(binding, card, expected_message_id), a compare-and-set on card.message_id (absent when none expected) and attribute_not_exists(archived_at) (reliability.md guarded updates); a lost guard is INCIDENT_BINDING_CONFLICT and the caller re-reads. IncidentStore.list_bindings(incident_id) queries the partition. Read tolerantly: an ill-formed card map is logged and read as no card (the card is a rebuildable projection, rule 5; the recovery in D4 prevents a duplicate). Rejected A (one card per record, version churn on the record every repost) and C (new table, terraform and IAM for one consumer). Stress test: API-only 0 bindings -> 0 cards; ordinary 1 -> 1; secondary conversations 1+n -> 1+n; rebind archives the old binding -> old card final and frozen (guard refuses writes), new binding gets a new card; parent/child each has its own bindings; legacy open incident -> D7; Teams -> MessageReference.system teams, activity id in message_id. Reversible: the attribute is additive and ignored by today's parser.
D2 ADR (slice 1, needs a Lane A line first, shared ADR): incident-management.md replaces "primary message and central modal (direction)" with a decision: the card is a projection of the record (workplace-systems rule 5), one per active bound conversation, its reference on the binding; every change rebuilds the whole card from the record (new block_ids); notices go in the card's thread; the card is pinned (a failed pin is logged); an archived binding's card is rendered final and frozen; an uncertain post is recovered by finding the bot's own card (message metadata event_type incident_card, payload incident_id) before reposting; a gone card is reposted. Dated Changes line. No platform-wide rule until a second consumer (platform-transports.md unchanged).
D3 languages.md (shared ADR, a Lane A line first): the label rule (TASK-145.10.3) says a Slack button shows the first language, but production already differs: the stale notice's buttons (TASK-145.9.2.4, #1913, slack_nudge.py _button) join every language with " | " cut at 75 characters, and decision 2 wants "Statut / Status". Fix: the cap is judged against the joined label: a label whose " / "-joined form (the calendar-title joiner of platform-transports.md) fits the platform's cap (a Slack button: 75 characters) carries every language in the instance order with equal style; one that does not shows the first language and the body carries every language. Basis: the Federal Identity Program design standard allows a double-sided format with equal prominence or separate unilingual versions; a shared Slack message cannot be per-viewer, so the double-sided form applies, and the per-user language stays in views (Details opens the modal in the clicker's language, as the Canada.ca language toggle gives each person their language). One shared Slack helper renders a capped label (208.2); the stale notice's buttons move to it (" | " to " / ", a fix to the ADR, named in 208.2's PR; slack_nudge.py is not in an open Lane A layer, Lane A line first).
D4 Port additions (core/api.py IncidentConversation, Slack adapter, fake): post(..., thread: MessageReference | None, metadata: CardMetadata | None) (Slack metadata event_type incident_card, flat payload {incident_id}; event types allow no periods); update(message, text, blocks, metadata) (chat.update; Tier 3; block_ids left to Slack so each update gets new ones); pin(message) (pins.add, Tier 2; already_pinned is done; too_many_pins, not_pinnable, missing scope logged; a platform without a channel pin, Teams channels have no Graph pin API, reports unsupported); find_own_card(conversation, incident_id) (conversations.history with include_all_metadata, Tier 3 for this internal app, bounded pages, newest first; the adapter already reads history for transcripts, so no new read scope). Gone mapping: message_not_found -> repost; is_inactive (chat.update in a frozen or archived channel; added to [slack] not_writable_errors in 208.1, today missing) and the other not-writable codes -> skip and log. Teams parity: update by activity id fits MessageReference.message_id.
D5 Card model and projector (response/service/card.py). The binding's card map also stores rendered_version (the record_version last rendered) and the renderer's layout version, so a refresh skips a card already current and the convergence loop has a stored mark. IncidentCard frozen dataclass built from the record only (title, severity, status, roles, report and video-call links, source alert, closed flag, final "moved" state for an archived binding); CardRenderer protocol implemented in response/entrypoints/slack_card.py (Block Kit; bilingual labels via MultilingualText from shared languages; people-written text once). CardProjector.ensure(binding) posts once (claim incident:card:{incident_id}:{binding_key} in the IdempotencyStore; before posting, find_own_card recovers an uncertain post), pins, stores the reference with set_binding_card. CardProjector.refresh(incident_id) renders every active chat binding that has a card: render, chat.update, re-read the record, repeat while record_version moved, bounded by [incident_response] card_refresh_attempts (default 3) so concurrent changes converge on the newest record; an update hitting message_not_found reposts through ensure with the old message id as the expected value.
D6 Flag: [incident_response] card_enabled: bool = False (configuration.md: a deploy-time setting flipped by a reviewed PR; no runtime toggle needed, so no OpenFeature, which arrives with TASK-37.4.2.2 for webhooks). It gates creating cards only; refresh and threading act on any binding that already has a card. Rollback of the flip is then one revert: new incidents return to the old posts, existing cards stay current. local.toml sets it true for the dev workspace check; production stays false until the flip slice.
D7 No backfill and no reconcile job (human, 2026-12-15): only incidents declared after the flip get a card; incidents already open keep their separate posts, and refresh and threading act only on bindings that have a card. The card is a projection (workplace-systems rule 5) without the standing reconcile that rule asks for: incident-management.md records this as a decided gap (event-driven refresh only, no reconcile until a later task), so the rule is not silently broken. A later task may add one on the incident-list rebuild's pattern (TASK-145.12.3).
D8 Card content (decision 6, within 50 blocks; worst-case test): header title (people text, once); the severity line as the warning section (decision 5; parity: shown whenever rated; replaces the separate severity field), status, the five roles (unset roles absent); the source alert section (link and sender text once, or the unlinked text) when present; actions: Meet and report link buttons (no URLs shown), Roles, Status / severity update (existing update modal), Details / Détails (show modal, clicker's language); a context line pointing to /sre incident help. Next steps and Quick actions removed (with the old posts, slice 6).
D9 Thread: on-call unavailable becomes the card's first thread reply at declare (it is a declare-time fact, not on the record). Status, severity, roles and close notices become replies in the primary binding's card thread; with no card they stay top-level as today. Secondary bindings get card refreshes but no notices until TASK-165.5 decides their audience.
D10 Q5 bookmarks and canvas: keep both, unchanged. Bookmarks (report, Meet, source alert): the channel header stays visible however far the card scrolls, adds no messages (the problem the card solves), is the vendor norm (incident.io channel bookmarks, FireHydrant's bookmark step), and the 100-per-channel limit is far off. Canvas: kept as the responders' hand-written notes tab, content the card cannot hold (a projection overwrites hand edits); incident.io keeps a canvas for long detail and Rootly (changelog 2026-09-24) now refreshes a canvas while keeping typed notes. incident-management.md:14 lists both among what users depend on (TASK-97); dropping either would be a named change with no replacement (migration.md step 4). Its placeholder text and any template are out of scope.
D11 Pin scope timing: pins:write on the production app is a Slack app settings change; under the holiday pause (no production settings change 2026-12-18 to 2027-01-11) it is done after the pause, before the flip (208.5), and on the dev app before the dev workspace check. The scope stays a human UI step because TASK-209 (manifest as code) is deferred. Slice 2 can merge before it because a missing scope only logs (decision 4). Deviation from "before the pin slice merges": proposed for approval.
D12 Visibility: a secondary binding in a wider-audience conversation must not show more than that conversation may see; no writer creates secondary bindings yet, so the rule is written in the ADR (D2) and enforced by the first writer (TASK-165.5, cascade).

CASCADE (applied only after approval; doc-15 tasks are Lane A's: a line for Lane A in doc-11's open decisions first)
- TASK-165.11 (doc-15 row 8a: a use case is confirmed at pickup first): AC "if the rebind proceeds, the old binding's card is rendered final ('moved to <new conversation>') before its binding is archived, and the new primary binding gets a card (CardProjector.ensure)".
- TASK-165.5 (doc-15 row 8: whether workstreams stay in v1 is confirmed first): AC "a child incident's conversations carry the child's card; a secondary binding's card shows only what that conversation may see (visibility policy, incident-coordination.md)".
- TASK-189: AC "the card's closed rendering is written before the conversation is archived (chat.update answers is_inactive afterwards and the bot cannot unarchive)".
- TASK-151: note "the incident card is a consumer of the message_not_found outcome (repost) and of is_inactive, added to not_writable_errors by TASK-208.1 (skip); 151's documented outcomes keep that behaviour".
- TASK-140: none (the card shows the status field, not public update text).

SIZE GATE: split into six subtasks, each one PR from origin/main, in order (each waits on the previous merging).
208.1 ADR and storage (dark, no consumer): incident-management.md decision (D2), languages.md sentence (D3), IncidentBinding.card, binding item card map, list_bindings, set_binding_card with its guard, fake parity, IncidentConversation update/pin/thread/metadata/find_own_card with the Slack adapter and fake (D4). ~330 prod LOC, ~9 files. Revert: one revert, no data written.
208.2 Card and declare behind the flag (dark: flag off in production): IncidentCard, CardRenderer, Slack renderer (worst-case 50-block and 3000-character test), CardProjector.ensure and refresh (D5), card_enabled and card_refresh_attempts settings (base false, local true), declare posts and pins the card instead of the six posts, on-call unavailable in the thread, canvas skipped (D9, D10), catalogue keys en-US and fr-FR. ~400 prod LOC incl. YAML, ~10 files. Revert: one revert.
208.3 Refresh and threaded notices (dark): status, severity/fields, roles and archive/close call refresh and post their notice in the card's thread (D9); the convergence test (AC #3). ~200 LOC, ~8 files.
208.4 Buttons (dark): Roles, status/severity update and Details / Détails action handlers (registered ids incident.response.card.*), each opening the existing modal in the clicker's language (AC #5). ~200 LOC, ~5 files.
208.5 Flip (production-changing, not before 2027-01-12; after pins:write on both apps and a dev workspace check): one configuration PR, production.toml card_enabled = true. Blast radius: every incident declared after the deploy gets the card instead of the six posts; incidents already open keep their posts (D7). Rollback: one revert plus the deploy; existing cards keep refreshing (D6). User announcement and screenshot list ship with it.
208.6 Contract (deletion only; prepared in 208.5's session, its PR open meanwhile; merges after migration.md step 5's exit criterion: 208.5 deployed 7 days, no revert, at least one production declare on the card): delete the six old posts, the next-steps and Quick actions catalogue keys and the card_enabled flag (incidents still open from before the flip then get no new old-style posts: declare-time posts are their only ones, so nothing in them breaks) (a release toggle is removed once it has served, Fowler, Feature Toggles). Not bound by the size gate.

Shared files (doc-11 open decisions line): decisions/incident-management.md (also in Lane A's open #2019: Changes list, the later PR rebases), decisions/languages.md, app/features/incident/response/README.md (#2019), core/domain.py, core/store.py, core/api.py, core/adapters/slack.py and in_memory.py (Lane A's later TASK-165.2.5-165.2.7), response/service/declare.py (TASK-165.2.5, waits on TASK-34), app/config/base.toml and local.toml (shared hotspot).

TESTS (per slice, TDD; app/tests/unit/features/incident/...): set_binding_card guard (absent expected, stale expected, archived binding refused) on store and fake; parse tolerance (old item without card; ill-formed card); find_own_card recovery; renderer worst case under 50 blocks and 3000 characters, labels in every configured language in instance order, people text once; declare with the flag on posts one card, pins it, a re-run posts none, a pin failure does not fail declare; flag off unchanged (existing declare tests untouched); refresh converges with two concurrent changes; message_not_found reposts and replaces the reference; archived conversation skipped; notices threaded when a card exists, top-level otherwise; Details opens the show modal in the clicker's language.

CHANGE NOTICES: none for 208.1-208.4 and 208.6 (dark or deletion behind an announced change); no developer notice (nothing a caller or operator sees). 208.5: user announcement and screenshot list (draft in the notes).

HUMAN STEPS: before the dev workspace check: pins:write on the dev Slack app and reinstall; after 2027-01-11 and before 208.5 merges: pins:write on the production app and reinstall (Slack app settings > OAuth & Permissions > Bot Token Scopes > add pins:write > reinstall), confirmed by a pins.add in a TEST incident.

ASSESSMENT (2026-12-15, human ask: ADRs, open docs doc-1, doc-2, doc-11, doc-15 and stacks, prior and upcoming tasks, cited practice)
- Card reference (D1): ADR gap (no stored posted-message reference anywhere; the two update_message callers act on the ts of the message pressed). Prior: bindings TASK-145.7.1, 145.7.3, 145.7.7; legacy upgrade rules. Upcoming: 165.11, 165.5, 189, 151 (cascade). Practice: Slack message metadata and chat.update docs; Teams updateActivity by activity id; Azure Materialized View (disposable, rebuilt from the source). Option B kept.
- Labels (D3): ADR conflict, already in production (stale notice buttons). Fixed in languages.md with FIP basis; one helper.
- Bookmarks and canvas (D10): incident-management.md:14 inventory; migration.md named changes; vendor practice moving toward kept canvases. Changed: keep both.
- Pin (D4, D11): no ADR; transport-slack.md scope list by hand until TASK-209 (deferred); pins.add errors and Teams channel gap recorded.
- Flag (D6): configuration.md (deploy-time setting; OpenFeature only for runtime toggles) and the postmortem flag precedent (2026-10-23); Fowler: static release toggle, removed soon after; deletion timing from migration.md step 5 (208.7).
- Existing incidents (D7): the reconcile proposed in v2 (rule 5) was dropped by the human; recorded in the ADR as a decided gap; new incidents only.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 (human): plan v3 approved: v2 as assessed at program scope (option B, the languages.md capped-label fix with the stale notice moving to ' / ', bookmarks and canvas kept, pins:write after the pause, conditional cascade) without the reconcile job: only incidents declared after the flip get a card. Subtasks TASK-208.1 to 208.6 created. Cascade written to TASK-165.11, 165.5, 189 (one AC each) and TASK-151 (note).

User announcement draft for TASK-208.5 (written for the bot's users):
Hi everyone, new incident channels now open with a single incident card.
You still declare an incident with /sre incident and every command still works. Before, a new incident channel started with separate messages for the report, the Meet link, the severity, the source alert and a list of next steps, and every change added another message. Now one pinned card at the top shows the title, severity, status, roles and the source alert, with buttons for the Meet, the report, roles, updates and Details / Détails. The card updates itself when something changes, and who changed what is kept in its thread. Incidents opened before today keep their current messages. Run /sre incident help for the full command list.
Screenshots below. If anything looks off, let us know!

Screenshots (dev workspace, a TEST incident): 1. the new channel with the pinned card (SEV2, with a source alert); 2. after a status change, the updated card and its thread notice; 3. Details / Détails clicked by a French-language user, the modal in French; 4. Roles: an Operations Lead assigned, the card and its thread reply.

2026-12-16 (TASK-208.1 implementation): plan D1/D5 corrected: no rendered_version or layout version on the card (record_version is a shape marker, not a revision); the lookup is the generic find_own_message with a MessageTag. Details on TASK-208.1's comment.

2026-12-16 (human): the holiday pause covers webhooks only (no comprehensive survey yet of what enforcing the new endpoint or floor would break); incident work lands as soon as possible to support large incidents before the holidays. TASK-208.5's 'not before 2027-01-12' (plan v3 D11, slice 208.5) is lifted: the flip follows TASK-208.4's merge, after pins:write on both apps and the dev workspace check.

2026-12-17 close: ACs checked against the slices' notes. #1 TASK-208.1 AC #1 (#2021). #2 TASK-208.2 AC #1; unconditional since TASK-208.6. #3 TASK-208.3 AC #1 and #2 (block_ids left to Slack so each chat.update gets new ones, plan D4). #4 TASK-208.2 AC #4. #5 TASK-208.4 AC #1. #6 TASK-208.2 AC #5; the flip is TASK-208.5 and the delete TASK-208.6. #7 each slice's gate AC (TASK-208.1 to 208.6). #8 TASK-208.1 AC #2 and #3 (on the IncidentBinding, guarded set_binding_card), TASK-208.2 AC #1 (own-card recovery), TASK-208.3 AC #3 (repost and reference replaced). #9 TASK-208.2 AC #2. #10 TASK-208.2 AC #3. #11 plan v3 (2026-12-15): bookmarks kept (stay reachable however far the card scrolls, add no messages, the vendor norm) and canvas kept (responders' hand-written notes the card cannot hold), reasons in the plan. TASK-207's open AC #10 is a production measurement in Lane A; its code (TASK-207.1 to 207.4) is merged, so it does not hold this task.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-10T13:58:00Z

---

2026-12-10 (human): promoted from DRAFT-11 and queued in doc-11 as row 18.L14 after 18.L13 (TASK-207). Decided: compact bilingual card with a Details / Détails button opening the central modal in the user's language (no languages.md change); change notices go in the card's thread. Plan in full at pickup (/plan-task 208); the size gate splits it. Open questions Q1-Q5 are in the description.

---

created: 2026-12-10T14:55:00Z

---

2026-12-10 (human): Q1 pin the card; Q3 severity warning and source alert are card sections; Q4 severity, status, roles with direct buttons, Meet and report link buttons; next steps and Quick actions removed; Q5 bookmarks and canvas reassessed at planning. Q2 assessed (ADR gap): option B, the card MessageReference on IncidentBinding, proposed for approval at /plan-task with the matrix and the cascade to 165.11, 165.5 and 189 in the description.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
One pinned, bilingual incident card per bound conversation, rebuilt from the record on every status, severity, role and close change, with change notices in its thread and Roles, Status, Severity, Details / Détails, video call and report buttons; it replaces declare's six separate posts. Delivered in six slices: TASK-208.1 (#2021, ADR, binding card reference, conversation port), 208.2 (card model, renderer, declare post and pin), 208.3 (refresh and threaded notices), 208.4 (buttons), 208.5 (#2031, on in production 2026-12-16), 208.6 (#2033, old posts and card_enabled deleted; soak waived by the human). Bookmarks and canvas kept.
<!-- SECTION:FINAL_SUMMARY:END -->
