---
id: TASK-145.9.2
title: Cut over floppy-disk timeline capture and the stale-channel nudge
status: Done
assignee: []
created_date: '2026-11-09T19:06:00Z'
updated_date: '2026-11-30T17:29:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.1
  - TASK-145.8.1
  - TASK-145.8.5
  - TASK-145.7.10
  - TASK-145.8.5.2
  - TASK-64
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9
priority: medium
type: feature
ordinal: 517000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L L10b. Reaction handlers registered by incident.response write timeline records through TASK-145.8's timeline store and report entries through L10a; the stale nudge registered by response's background-job hookimpl, posting the prefixed archive id; jobs/scheduled_tasks.py no longer imports it; incident_document.py deleted when no caller remains; the 36.1.5 pins rewired.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The capture and nudge pins pass; only the assertions of the approved named changes N1, N4, N5, N7 and N8 are edited, citing the ruling; captured entries keep the same key on re-capture (checks parent ACs #1, #2, #5, #7, #8)
- [x] #2 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
- [x] #3 The stale notice's ignore button moves to incident.response (moved from TASK-145.8, TASK-145.8.5 OQ3): registered with the archive_channel alias scoped to the ignore value (TASK-145.8.5.2); new notices are Block Kit with one action id per button owner (incident.response archive and ignore, incident.postmortem schedule)
- [x] #4 The report's timeline document read returns a classified OperationResult (a missing document is NOT_FOUND, a refused read UNAUTHORIZED, a timeout TIMEOUT) instead of collapsing every failure to DOCUMENT_UNREADABLE; the reacting user's notice is unchanged and decisions/incident-management.md's report-errors line drops the timeline exception (TASK-145.9.1 OQ4, human 2026-11-18)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
REVISED 2026-11-30 after the human's review: the four-layer split (OQ1) is APPROVED and the subtasks are created; OQ2-OQ9 re-assessed at program scope (section 9, evidence in the comment of the same date), awaiting approval. Planned in full against main abeff06e (#1900) plus 18.L9b.1 (56ec83ad, #1901 open).  Line anchors are that tree's.

## 1. Grounded state
- Capture: modules/incident/incident_helper.py:136-139 (two matched, two ack-only listeners); handlers, return_messages, _notify_timeline_failure, get_incident_document_id and the text helpers in modules/incident/incident_conversation.py. They resolve the incident by channel name (incident-*) and the report by the "Incident report" bookmark. No incident record is read and no timeline record is written today.
- Nudge: jobs/scheduled_tasks.py:23, :167-173, :184-186 -> notify_stale_incident_channels.py (daily 16:00 UTC, scheduler default lease) -> integrations/slack/channels.py get_stale_channels (public channels named incident-NNNN-, created over 14 days ago, no message carrying `team` among the newest 10 of the window).
- Ignore: archive_channel_action's ignore branch (chat_update in English, whole body to Sentinel). schedule_retro is TASK-145.10.4's; archive is already response's (slack_archive.py).
- incident_document.py is a 4-line stub; tests/modules/incident/test_incident_document.py is 1 line.
- is_incident_channel and get_incident_document_id stay: callers schedule_retro.py:69,:75 and modules/dev/incident.py:15. get_stale_channels stays: incident_helper.stale_incidents (TASK-145.12.2).
- GAPS found: (G1) SlackCommandRegistrar has no event registration (contracts/slack/registrar.py: commands, block and attachment actions, views). (G2) TimelineStore is sync, append only, and not exported by core/api.py. (G3) no port reads one message by id, and none says whether a person posted since a time without reading the whole transcript and its threads. (G4) fetch_document_snapshot (google_docs.py:176) catches HttpError only: a read TimeoutError escapes the legacy handlers (they catch SlackApiError and ValueError), so the reacting user gets no notice. (G5) incident.postmortem does not exist until M3, so a notice carrying a button with its id has no listener.
- No terraform, IAM, SSM or env-name change: iam.tf grants PutItem and DeleteItem on every table in local.dynamodb_table_arns, the timeline table included (dynamodb.tf:418). So no deploy-checks run.

## 2. Size gate: TRIPS
About 900 production LOC, over 10 files, contracts + integrations + server + core + response + jobs, dark ports mixed with two production cutovers (one per user surface). Proposed: TASK-145.9.2 becomes the coordinator, four subtasks stacked above 18.L9b.1:

| Row | Subtask | Kind | Est. prod LOC / files |
| 18.L10b.1 | 145.9.2.1 registrar event listeners (G1) | dark | ~110 / 4 |
| 18.L10b.2 | 145.9.2.2 core ports: async TimelineStore append/remove, captured_entry_id, message read, people-posted read (G2, G3); devcontainer bindings table if OQ7 says so | dark | ~320 / 8 |
| 18.L10b.3 | 145.9.2.3 capture cutover, classified document read (G4), legacy capture deleted | production | ~240 new, ~290 deleted / 9 (exception, section 5) |
| 18.L10b.4 | 145.9.2.4 nudge and ignore cutover, dev stale | production | ~260 new, ~180 deleted / 10 (exception, section 5) |
L10b.3 and L10b.4 do not need each other; each is one git revert. L10b.1 and L10b.2 combined in one PR would be ~430 LOC over 3 subsystems (over the gate), so they stay apart.

## 3. Steps
### L10b.1 (branch stack-l2/task-145.9.2.1-slack-events)
1. contracts/slack/registrar.py: register_event(event_type, listener). Native Bolt listener, acks first. One listener per event type; a duplicate or blank type aborts boot. No prefix (event types are Slack's) and no matcher: the listener filters and returns.
2. integrations/slack/provider.py: store in _events, attach in _attach_interaction_listeners (runs before the legacy handlers, Bolt runs the first listener that matches, transport-slack.md), log with the others. server/plugins/slack_registrar.py: pass through.
3. tests/factories/slack.py fake; decisions/transport-slack.md gains an Events paragraph and Changes line.
Tests: tests/unit/integrations/slack/test_slack_provider_event_listeners.py (registered, duplicate, blank, after attach raises, dispatched ahead of a legacy listener); tests/unit/server/plugins/test_server_plugins_slack_event_listener.py.
### L10b.2 (branch stack-l2/task-145.9.2.2-capture-ports)
1. core/adapters/timeline_items.py: captured_entry_id(message) = uuid5(TIMELINE_NAMESPACE, system|tenant|conversation|message id).
2. core/store.py: TimelineStore async append and remove(entry_key parts); the existing sync body becomes _RecordTimelineStoreCalls, still used inside RecordIncidentStore's offloaded calls; RecordTimelineStore offloads (StatusUpdateStore precedent). remove uses RecordStore.delete, an absent key is a success. core/api.py exports the Protocol and build_timeline_store; in_memory.py fake.
   Key needs no read: posted_at is the message ts (microseconds), entry_id is derived, so removal deletes by key.
3. core/api.py and adapters/slack.py: IncidentTranscriptReader.read_message(conversation, message_id) -> CapturedMessage (frozen, domain.py: author, text, posted_at, reference with permalink). reactions.get for the exact message, chat.getPermalink, profile real_name, then forwarded-message, image and mention text as the legacy helpers do (moved, output unchanged). read_permalink for removal (a deleted message cannot be read).
4. IncidentTranscriptReader.people_posted_since(conversation, since) -> OperationResult[bool]: pages history, true at the first message from a person (reuses _is_channel_event, _is_bot_post); no name lookups, no thread expansion.
Tests: tests/unit/features/incident/core/test_incident_core_timeline_store_parity.py (append, replay, remove, remove absent, store failure), test_incident_core_captured_entry_id.py (same message same id; another tenant or conversation differs), test_incident_core_slack_message_read.py (thread reply, forwarded, image, mention, missing message, no permalink, unclassified error raises), test_incident_core_slack_people_posted_since.py (bot only, system only, person on page 2, failed first page, failed later page).
### L10b.3 (branch stack-l2/task-145.9.2.3-capture-cutover)
1. core/adapters/google_docs.py: fetch_document_snapshot returns OperationResult[DocumentSnapshot] (404 NOT_FOUND, 403 UNAUTHORIZED, TimeoutError TIMEOUT, unusable body DOCUMENT_UNREADABLE); update_timeline_section returns that result when nothing was sent, and keeps the last write's result once a write was sent. in_memory.py, api.py docstrings, incident-management.md report-errors line.
2. response/service/capture.py: capture_message and remove_message: find_incident_for_conversation, read, the record write first, the commit point; a failed record write stops and is reported; the report write follows, its failure reported and never rolled back (OQ2, incident-management.md 'Writes that fan out'). Removal in the same order. No report is a skipped stage (OQ3). The work is claimed on the Slack event_id through the response Claims port (reliability.md, Idempotency): a redelivered add after a removal must not bring the entry back; a failed run releases the claim.
3. response/entrypoints/slack_capture.py: registrar.register_event for reaction_added and reaction_removed; anything but floppy_disk acks and returns; asyncio.run at the edge; notice through registrar.reply.post_ephemeral in reply_languages(None). Not an incident: silent. A lookup that fails on a transient store error uses its own neutral text (OQ9): the bot could not check whether this conversation is an incident, so the message was not saved.
4. locales/incident.*.yml timeline keys move to response/locales; slack.py and providers.py wiring.
5. Delete: incident_helper.py:136-139, the capture handlers and text helpers in incident_conversation.py, incident_document.py, their tests, the incident timeline keys; INVENTORY.md rows 60-63; features/incident/README.md legacy section.
### L10b.4 (branch stack-l2/task-145.9.2.4-nudge-cutover)
1. response/service/nudge.py: list_open; declared_at older than stale_after_days; Slack primary conversation; join (archived or refused: skip); people_posted_since false -> post. Each post is claimed first through the IdempotencyStore, key incident.response:stale_nudge:<incident_id>:<UTC date> (TASK-99 AC #2; a Tier-2 body is safe to run twice, the lease is only an optimisation). One failed channel does not stop the run; a failed list_open raises to safe_run's boundary.
2. response/entrypoints/slack_nudge.py: Block Kit notice (MultilingualText, shared_languages per conversation) with incident.response.archive, incident.response.ignore and incident.postmortem.schedule (constant in common/vocabulary.py); archive registers as a block action too; ignore as block action plus attachment alias {archive_channel: (ignore,)}; reply through registrar.reply.update_message.
3. [incident_response] stale_nudge_schedule "16:00", stale_after_days 14, stale_nudge_lease_ttl_seconds (default: the scheduler's current default); base.toml; texts render the days. Registered in plugin.py only when the Slack tenant is configured (already required); job_name stays notify_stale_incident_channels so the lease name is shared across the rolling deploy.
4. Sentinel: sent_stale_channel_notification and incident_channel_archive_delayed keep their names, ids-only messages (observability.md).
5. G5 bridge: incident_helper.register gains bot.action("incident.postmortem.schedule")(archive_channel_action) with TODO(TASK-145.10.4), deleted by M3 with its other legacy registrations (migration.md rule 1). The handler reads only channel, user, trigger_id and the button value, which block_actions also carries.
6. Delete: notify_stale_incident_channels.py, the scheduler import and job, the ignore branch, handle_stale_dev_command (OQ5) and their tests; INVENTORY.md row 59.

## 4. Traceability
AC #1 -> L10b.2 steps 1-3, L10b.3 (test_incident_conversation_reaction_surface.py, rewired) and L10b.4 (test_incident_stale_channel_job_run.py, rewired); pin edits only as named changes below. AC #2 -> each layer's gates. AC #3 -> L10b.4 steps 2, 5 (test_incident_channel_archive_surface.py ignore pin; new test_incident_response_stale_notice_blocks.py). AC #4 -> L10b.3 step 1 (test_incident_core_report_timeline_update.py: 404, 403, timeout before a write, read failure after an unconfirmed write stays TIMEOUT). Enabling: L10b.1.
Service tests: test_incident_response_capture_service.py (happy; re-capture one record and one report entry; not an incident; ambiguous; no report (skipped, said to the user); record fails, report never written; report fails, record kept; redelivered event after a removal; claim held; claim released after a failure; removal of absent; store down), test_incident_response_nudge_run.py (stale; young; person posted; run twice in one day posts once; two concurrent runs post once; bots only; archived skipped; not joinable skipped; one post failing; list_open failing; API-only incident with no conversation skipped), test_incident_response_ignore_action.py. Plugin test: the job registers with name, schedule and TTL.

## 5. Named changes (migration.md step 4) and exceptions
N1 (b) the incident is found by record, the report from record.report, not by channel name and bookmark; pin test_floppy_disk_reaction_outside_an_incident_channel_only_reads_the_channel edited (no Slack call at all). A channel named incident-* with no record captures nothing.
N2 (b) timeline records are written and deleted with the report entry; nothing user-facing reads them (TASK-147 flag).
N3 (a) a read timeout now notifies (unconfirmed wording), it was an unhandled exception.
N4 (b) the nudge's candidates are open records, not public channels by name: a Closed incident drops out, a private incident channel the bot is in is included. Pins on listing pages, failed listing and non-matching names become test_legacy_only_* and are deleted by the cutover; the age pins are seeded through the record.
N5 (b) the notice is Block Kit, one id per button; pin test_quiet_old_incident_channel_gets_one_bilingual_notice_with_three_buttons edited.
N6 (a) activity reads every page, not the newest 10.
N7 (b) both Sentinel messages hold ids only; pin test_nudge_is_recorded_as_a_sentinel_event_naming_the_channel edited (no channel object). Human: check no Sentinel query reads message.channel.name.
N8 (b) the ignore reply is in the instance languages; pin test_ignore_rewrites_the_notice_without_buttons edited.
N9 (d) /sre dev stale retired (OQ5).
AC #1 says assertions unchanged; N1, N5, N7, N8 edit four pins. Proposed AC wording in the comment.
Deletion rides with each flip (migration.md step 5), moved text helpers counted once: exceptions requested for L10b.3 and L10b.4 on deleted lines only; new lines stay under 400.

## 6. Domain model
No record shape change: captured entries are the existing TimelineEntry kind message with source_message; CapturedMessage is a read result, never stored. Evolution gate: a second chat platform holds (id includes system and tenant; read_message is behind the port); an incident with two bindings captures from either; a message edited after capture keeps its stored text; two people reacting, one removing: the entry goes (legacy behaviour, TASK-147.1 decides permissions). No migration or backfill.

## 7. Assumptions to verify
A1 Bolt runs the first matching listener for events as for actions: the L10b.1 dispatch test. A2 permalink of a thread reply equals the legacy one: existing reply pin. A3 no other listener needs reaction events: rg "\.event\(" gives incident_helper.py:136-139 only. A4 the timeline table (provisioned, 2 WCU) takes captures: one write per reaction. A5 production's open records: an open item that cannot be parsed fails the whole nudge run (list_open rule); the 18.L8 report said pending 0.

## 8. Blast radius and rollback
L10b.1, L10b.2 dark. L10b.3: capture and removal for every incident; one revert restores legacy capture (records already written stay unread). L10b.4: the 16:00 nudge and its buttons; after a revert, Block Kit notices already posted lose their archive and ignore buttons (schedule keeps working only while the bridge line is in), attachment notices keep theirs; fix-forward is preferred once notices are posted. Merge L10b.3 and L10b.4 on separate days, each in a quiet window; L10b.4 well before or after 16:00 UTC. Ordering: 18.L9b.1 merges first (exit criterion) since these stack above it. Post-deploy: react and remove in a test incident (report entry once; removal clears it); a stale test incident's notice and its three buttons after the next 16:00 UTC run.

## 9. Questions, program-scope assessment (2026-11-30)
OQ1 APPROVED (human): four layers, subtasks 145.9.2.1-145.9.2.4.
OQ2 SETTLED BY ADR, first recommendation withdrawn: record first, a failed record write stops, the report follows (incident-management.md 'Writes that fan out', TASK-145.8.4). Reading flag-off as 'behaves as today' does not conflict: finding the incident already needs the record store.
OQ3 SETTLED BY PRECEDENT: a missing report is a SKIPPED stage named in the reply (TASK-145.8.4 report_skipped); an incident with no report is complete (Bindings, API first). Recommend a skipped text of its own, not save_failed.
OQ4 NO GAP: migration.md step 4 (behaviour stays by default) and doc-11 (TASK-189 is off-path and does not block). Keep the three buttons. TASK-189 to be re-cut, see comment.
OQ5 SETTLED: delete, kind (d), as TASK-145.7.10 OQ1 retired the dev commands; the 2026-11-17 ruling allows it.
OQ6 ADR-BACKED (migration.md rules 1 and 4, incident-management.md common/ action ids) with a GAP: nothing says a subdomain may render a control of another plugin only while that plugin is enabled. Recommend the bridge now and the rule in TASK-145.10.4.
OQ7 PRECEDENT, scope widened: the table's own task provisions the devcontainer (TASK-83.3); TASK-145.7.1 and the webhook inbox task missed it, and no check compares the script with terraform.
OQ8 PARTLY SETTLED: TASK-99 AC #2 requires one nudge per period (now in the plan). Cadence and snooze are TASK-189's; the reply's false 14-day promise is reworded here (its pin is edited by N8 anyway).
OQ9 TOO LARGE for these layers: a design session (proposed TASK-200) feeding TASK-147.1; L10b.3 stays at parity and keeps only the neutral lookup text.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-10: captured_entry_id is built here (uuid5 under TIMELINE_NAMESPACE in core/adapters/timeline_items.py from TASK-145.8.1); captured entries are TimelineEntry kind message with source_message, appended through TimelineStore.append.

2026-11-10 (TASK-145.8.7 planning): TimelineStore stays sync after TASK-145.8.7 because only the store bodies call it; when this task (or 145.9.1) gives it an async consumer, it becomes async def with its Record adapter offloading (decisions/outbound-clients.md async-port rule).

2026-11-16 (human, TASK-145.8.5.2 OQ7): claiming the ignore value makes the ignore branch of archive_channel_action unreachable; this task deletes that branch.

2026-11-16 (human, #1858 Q1-Q5 approved; production fix shipped without a task): the legacy capture now (a) captures the exact reacted-to message through reactions.get, a thread reply included, never its parent; (b) keys report entries by the Slack message (channel + full ts from the permalink), so same-second messages are distinct and removal no longer rebuilds the entry from the current profile and text; (c) posts a bilingual ephemeral notice to the reacting user when a save or removal fails or cannot be confirmed (keys in app/locales/incident.*.yml). #1858 pins (a) and (c) in tests/integration/legacy_surface. Scope for this task: the rebuilt capture keeps (a)-(c) with those pins passing unchanged; the notice keys move into incident_response's catalogue; captured_entry_id (uuid5 over system, tenant, conversation, message id) matches the report entry identity of (b).

2026-11-18 (TASK-64 split, human approved): the minimum hold is TASK-64.2; this task waits on it (through its TASK-64 dependency). Register with lease_ttl only; the hold is derived by the registry.

2026-11-18 (TASK-64.2 implemented, branch task-64.2-lease-minimum-hold, In Progress awaiting PR/merge): a leased job registered with lease_ttl now holds its lease after a short run for min(lease_ttl, interval - [scheduler] lease_hold_margin_seconds), a daily job its TTL; nothing to configure. Register only after TASK-64.2 is merged.

2026-11-30 (agent): the four layers are implemented (18.L10b.1 #1908, 18.L10b.2 #1909, 18.L10b.3 #1912, 18.L10b.4 #1913), each subtask Done. ACs #1-#4 checked on 18.L10b.4's tree: the capture, nudge, ignore and report-timeline tests pass, full gates in TASK-145.9.2.4's note. N10-N13 are named in the layers' notes and PR bodies. Nothing is open.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-16T15:51:00Z

---

2026-11-16 (human, TASK-145.8.4 OQ4): decisions/migration.md step 4 amended (rides with L6b): a cutover changes behaviour only as a named change of kind (a) legacy bug no pin asserts, (b) behaviour an accepted end-state ADR replaces, (c) expired deprecated form after a usage check, (d) retired surface; additions only by an explicit plan ruling. At planning, classify each behaviour change of this task by kind, pin it (test_legacy_only_* or edited pin citing the ruling) and list it in the PR body.

---

created: 2026-11-16T19:34:00Z

---

2026-11-16 (human, TASK-145.8.5 OQ3): the archive_channel callback is split by button value through value-scoped aliases (TASK-145.8.5.2): archive is TASK-145.8.5.3's, ignore is this task's (the nudge's delay, which rewrites the notice), schedule_retro is TASK-145.10's. Until TASK-145.10 lands, schedule_retro falls through to the legacy listener.

---

created: 2026-11-17T19:03:00Z

---

2026-11-17 (human, TASK-145.8.5.3 OQ2 and OQ6): (1) the rebuilt stale notice and the ignore reply follow the new i18n.md line: a request whose payload names no locale (block actions carry none) is answered in English and French, each from its catalogue. (2) /sre dev stale (modules/dev/platforms/slack.py handle_stale_dev_command) posts its own copy of the legacy notice with archive_channel and has no other owner: this task repoints it to the rebuilt notice's renderer or deletes it, before TASK-145.13 (AC #10) removes the value-scoped aliases.

---

created: 2026-11-18T00:01:00Z

---

2026-11-18 (human): depends on TASK-64's minimum-hold lease (reliability.md, 2026-11-18) before the stale-channel nudge registers as a leased job; a short run would otherwise nudge twice, once from each replica.

---

created: 2026-11-20T22:05:00Z

---

2026-11-20 (human, TASK-145.10 program-scope rulings): once an incident has a postmortem meeting (TASK-145.10.6 meeting lifecycle), the stale nudge shows 'Postmortem scheduled for <time>' (read live from the event) instead of the schedule button. Cut over only what TASK-189 keeps.

---

created: 2026-11-25T19:10:00Z

---

2026-11-25 (human, TASK-193 approved): the rebuilt stale notice (shared post) uses LanguagePolicy.shared_languages and MultilingualText; the ignore reply and other locale-less replies use reply_languages(None) (the instance languages), never a hard-coded pair.

---

created: 2026-11-30T14:44:00Z

---

2026-11-30 (agent, planning): plan proposed, awaiting approval; size gate trips, four layers proposed (18.L10b.1 to 18.L10b.4), no subtask created. AC proposals, not applied: AC #1 'pins pass with assertions unchanged except the named changes N1, N5, N7 and N8 listed in the plan'; AC #3 unchanged, with the schedule id handled by a one-line legacy bridge until TASK-145.10.4 (OQ6). If approved, TASK-145.10.4 gains 'deletes the incident.postmortem.schedule bridge in incident_helper.register and claims the id natively'. TASK-189 checked: To Do, no outcome.

---

created: 2026-11-30T14:58:00Z

---

2026-11-30 program-scope assessment of OQ2-OQ9 (human asked; decisions/, doc-1, doc-2, doc-11, doc-15, doc-17, doc-19, open tasks and drafts read). Human: OQ1 approved; OQ9 needs a redesign.
OQ2: ADR settles it (Writes that fan out); my 'attempt both' contradicted it and is withdrawn. TASK-34's outbox later carries the follower. reliability.md Idempotency also applies: claim on the Slack event_id (TASK-87 records the capture handler running four times for one message).
OQ3: precedent TASK-145.8.4/145.8.5.3 (SKIPPED stage). No gap.
OQ4: TASK-189 To Do; off-path by doc-11; conflict for TASK-189 to resolve, not this task: the 2026-11-20 ruling (Closed after Reviewed, archiving waits for it) against the archive button, which closes at once.
OQ5: migration.md step 4 (d), TASK-145.7.10 OQ1. No gap.
OQ6: gap: a control rendered for another plugin that is disabled is dead. Practice cited by transport-slack.md: one Block Kit action id per button, owned by its listener. Proposed rule (incident-management.md, common/): the rendering subdomain shows such a control only while the owner is enabled; mechanism decided in the TASK-145.10.4 plan.
OQ7: terraform/dynamodb.tf tables absent from .devcontainer/dynamodb-create.sh: sre_bot_incident_bindings and sre_bot_webhook_inbox (Lane B's table). Proposed: one tooling task, both tables plus a test comparing table names, keys and indexes with terraform, and one line in decisions/testing.md or cloud-portability.md (a table's own task provisions it locally). Coordinate with Lane B.
OQ8: TASK-99 AC #2, To Do, names this job; L10b.4 delivers it for this job, TASK-99 keeps the other bodies. Practice: incident.io repeats a nudge at a configured frequency and lets anyone snooze it for a fixed time or for the incident (docs.incident.io/incidents/nudges, /incidents/rule-based-suggestions); Rootly snoozes and pauses reminders. TASK-192 adds overdue reminders in the same conversation, so cadence must be designed once. Proposed for TASK-189: AC 'nudge cadence, snooze (stored where) and its relation to TASK-192's reminders'.
OQ9: gap. No ADR says what capture is when the store, Slack or the report is down. Parts a redesign must decide: delivery (acked before anything is durable; reliability.md says crash-surviving work goes on the queue, TASK-34; webhooks.md persists before it acknowledges); convergence (add and remove out of order; two people reacting and one removing; redelivery); cost and scope (a reaction in any conversation the bot is in causes a lookup); feedback (a failure is whispered once, a success is silent); edits and deletions of the captured message; permissions (TASK-147.1); other surfaces (API, Teams: DRAFT-6 AC #3); the report as a projection of the records rather than a second store. Direction to evaluate: level-triggered reconciliation. Slack holds the reactions, so a leased job compares the open incidents' reactions with the records and repairs both sides, events being only a wake-up (Kubernetes controllers: kubectl.docs.kubernetes.io/guides/introduction/resources_controllers, speakerdeck.com/thockin/kubernetes-controllers-are-they-loops-or-events). It may remove the need for a queue. Slack's 2025 history limits exempt internal apps (docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps). Vendor practice: configured emojis, message time kept, repeat reactions deduplicated (docs.rootly.com/incidents/incident-timeline/adding-events-to-timeline-via-slack, docs.incident.io/incidents/shortcuts); none documents removal by un-reacting.
Reuse check: a redesign keeps L10b.1, L10b.2 and the store and report services; it may replace L10b.3's entry point and notices (about 80-100 lines). Holding L10b.3 for it would hold TASK-145.13 and doc-15.

---

created: 2026-11-30T15:03:00Z

---

2026-11-30 (human): plan APPROVED as recommended, OQ2-OQ9 and the program-scope assessment. AC #1 reworded as approved. TASK-200 (capture design session) and TASK-201 (local tables) created; migration.md step 5 amendment rides with 18.L10b.1; 18.L10b.3 continues at parity.

---

author: agent
created: 2026-11-30T16:23:00Z

---

2026-11-30 (human, N10): fix the bugs if possible, expect the behaviour to be adjusted by TASK-200; N10 ships with TASK-145.9.2.3 as kind (a). Agent: N11 (empty text saved as its link) is added in the same layer and named in the PR body.

---

author: agent
created: 2026-11-30T16:35:00Z

---

2026-11-30 (human): N11 confirmed (a message that holds no text is saved as its link); TASK-200 may change it.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Capture and the stale nudge are incident.response's, in four layers; the report's timeline read is classified; the legacy capture, nudge and ignore code is deleted.
<!-- SECTION:FINAL_SUMMARY:END -->
