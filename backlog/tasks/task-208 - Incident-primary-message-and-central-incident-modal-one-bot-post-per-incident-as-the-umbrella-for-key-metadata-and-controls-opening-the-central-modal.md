---
id: TASK-208
title: >-
  Incident primary message: one card per incident conversation, updated in
  place, bilingual, with a Details button opening the central modal
status: To Do
assignee: []
created_date: 2026-10-07 15:17
updated_date: '2026-12-10T14:55:00Z'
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
- [ ] #1 decisions/incident-management.md turns 'The incident's primary message and central modal (direction)' into a decision with a dated Changes line: one card per bound conversation, rebuilt from the record, change notices in its thread, a Details / Détails control opening the central modal; languages.md unchanged and cited
- [ ] #2 Behind the flag, declare posts one card in the new conversation in place of the report, Meet, severity, source-alert, on-call-unavailable and next-steps posts; a re-run with the same idempotency key posts no second card
- [ ] #3 Each status, severity, role and close change rebuilds the whole card from the current record by chat.update with new block_ids and posts its notice as a reply in the card's thread; a test shows two concurrent changes converge on the newest record
- [ ] #4 The card's bot-written labels carry every configured language via MultilingualText, people-written text appears once, and the card stays within Slack's 50-block and 3000-character limits with a test at the worst case (every field and role set, longest catalogue strings)
- [ ] #5 The Details / Détails button opens the central incident modal in the clicker's language
- [ ] #6 With the flag off, users see today's separate posts unchanged; the flag flip and deleting the old posts are tracked as their own subtask
- [ ] #7 ruff, mypy, the make checks and pytest tests --ignore=tests/smoke pass for each slice, with output recorded in the notes
- [ ] #8 The card's MessageReference is stored where the approved domain-model gate decided (proposed: on the IncidentBinding, by a guarded update); an uncertain post is recovered by finding the bot's own card before reposting, and a card that is gone is reposted and its reference replaced
- [ ] #9 The card is pinned after it is posted; a failed pin (including a missing pins:write scope) is logged and does not fail declare
- [ ] #10 The card shows the title, severity, status, roles, the source alert and severity warning sections, and link buttons for the Meet and the report; the next-steps command list and Quick actions block are gone, with /sre incident help one context line away
- [ ] #11 The bookmark and channel-canvas outcome (keep, drop or reduce each) is decided at planning and delivered with the reason recorded
<!-- AC:END -->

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
