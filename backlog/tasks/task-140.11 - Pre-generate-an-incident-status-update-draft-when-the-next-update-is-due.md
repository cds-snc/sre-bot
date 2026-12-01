---
id: TASK-140.11
title: >-
  Draft incident status updates periodically once a responder starts them, with
  manual pause and resume
status: To Do
assignee: []
created_date: 2026-10-07 18:52
updated_date: '2026-12-01T16:46:00Z'
labels:
  - incident
dependencies:
  - TASK-140.6
  - TASK-140.10
references:
  - https://github.com/cds-snc/sre-bot/issues/1683
parent_task_id: TASK-140
priority: low
type: feature
ordinal: 335000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deferred (human, 2026-10-08): the current status-update feature is good enough; this task is not planned or implemented yet. It belongs to the comms subdomain (incident.comms, TASK-145.3); where this text says scribe or the scribe service, read comms. Business requirements are settled below; the implementation plan is written when the task is picked up.

Status updates for an incident always begin with a person: the first draft is made only when a responder presses Draft in the status-updates modal opened by /sre incident status-update. Today every draft is manual; NEXT_UPDATE_MINUTES (30) only sets the "next update" time printed in the text, and nothing drafts on a schedule.

A status update gives the state of things since the previous update, or since the incident began when it is the first one. The draft service already works that way: it reads the conversation since the latest update's transcript cutoff.

This task adds periodic drafting. It is opt-in and off by default for every incident: a responder turns it on with an explicit control in the status-updates modal (reachable later from the central incident modal, DRAFT-11). While it is on, the scribe prepares a fresh draft ahead of the latest approved update's next update time, so responders find a draft ready instead of starting from scratch. It also fixes stale next-update times on drafts that are reviewed long after they were made. Drafts are still only drafts: a person reviews, approves and copies every update by hand, as today.

Why pause matters: most incidents last a few hours, but the incident channel often stays open for days or weeks after the fix is deployed, for example while the retro is scheduled and held. Periodic drafting must not keep producing drafts during that time. A responder can pause it from the status-updates modal and resume it later. Pausing and resuming are always a person's action; the bot never pauses or resumes on its own. On resume a draft is prepared right away from the messages since the latest update (or since the incident began when there is none), with one model call when people have posted since. Periodic drafting also stops when:
- a responder approves a RESOLVED update, which has no next update time, so nothing is due afterwards;
- the incident is closed.

Rules that stay as they are:
- Security and unknown-flag incidents are never drafted periodically; only a manual Draft with confirmation drafts them (TASK-140.10, the service-level gate).
- Nothing is posted to the incident channel; drafts appear only in the status-updates modal (decisions/incident-management.md).
- With no new human messages since the latest update, the previous update is carried forward without a model call, so a quiet incident costs no model calls.
- An incident has at most one pending draft; a periodic run never adds a second one next to a pending draft. The store's conditional append already makes a concurrent manual Draft and periodic run converge on one draft.

Design direction (human, 2026-10-08):
- Storage: the on/paused state is per incident, so it is one more item in the incident's partition of sre_bot_incident_status_updates (PK INCIDENT#<id>, a non-UPDATE# sort key such as PERIODIC), not a field on a StatusUpdate record and not the legacy incidents table, which is retired with its adapter. Existing update queries already filter on begins_with(SK, "UPDATE#"), so listing updates is unaffected. It records on/paused, who changed it and when. Finding every incident with periodic drafting on needs a sparse GSI or a filtered scan; pick one when planning.
- Trigger: the simplest option is one interval job registered through the plugin BackgroundJobRegistry (register_interval) and run under a Tier-2 lease (jobs/scheduled_tasks.py) so only one replica runs it. Each run sweeps every incident with periodic drafting on and handles each one independently, so several incidents in parallel are covered and a failure on one does not stop the others. Model calls in one run may need bounded concurrency. The job is synchronous and the draft service is async, so the job needs an explicit event-loop boundary.
- Closed: the run checks the incident's status through incident core and skips closed incidents.

Settled (human, 2026-10-08, second session):
- Lead time: a periodic draft is ready about 5 minutes before the latest approved update's next update time.
- No notification: no message in the incident channel (not even ephemeral) and no DM; responders find the draft in the status-updates modal when they open it at the next update time.
- Label: a periodic draft is shown in the modal as prepared automatically with its time (for example "Prepared automatically at 14:25 ET") instead of a person as author.
- Human drafts win: if a draft made with Draft or Redraft is pending, no periodic draft is prepared and the pending draft is never replaced.
- One per approved update: if a periodic draft is not approved before the next update time passes, it is left as is; the responder presses Draft or Redraft to refresh it.
- Reopen: closing the incident stops periodic drafting; reopening does not bring it back. A responder turns it on again, consistent with "never paused or resumed automatically".
- Who: any responder who can open the status-updates modal can turn periodic drafting on, pause it and resume it.

Technical notes from 2026-10-08 research (for the future plan, not decisions):
- Scheduler: register_interval exists on the BackgroundJobRegistry contract (app/contracts/scheduler/registry.py; used by packages/oncall_sync) through the register_background_jobs hookimpl. The Tier-2 lease is still the private _tier2 wrapper in app/jobs/scheduled_tasks.py, so a package cannot declare it until TASK-64; until then a per-incident claim in the idempotency store (as packages/access/sync does) keeps one periodic draft per approved update across replicas. Scheduled jobs start only in production (server/lifespan.py), so the job cannot be observed in dev or staging.
- Draft service: draft_status_update (scribe/status_update.py) is async and keyed by conversation id; the sync job body calls it with asyncio.run, a system author and security_confirmed=False (the service itself refuses yes/unknown flags). The state item should hold the channel id so the sweep avoids the legacy channel scan.
- GSI vs scan: a sparse GSI over items with periodic drafting on is preferred. A filtered Scan bills every EN/FR update item read before filtering, against 2 provisioned RCU, and would throttle as history grows. The GSI needs its attribute, the index, an IAM "<table arn>/index/*" grant (terraform/iam.tf lists table ARNs only) and the .devcontainer/dynamodb-create.sh entry, applied before the code that queries it.
- Closed status: the run reads the incident's status through IncidentStore (core/store.py, get), which TASK-145.5.5 put on the records contract; the status-updates table and its RecordTable (status_updates_table) are in core/store.py beside RecordStatusUpdateStore (TASK-145.5.6). Legacy statuses: Open, In Progress, Ready to be Reviewed, Reviewed, Closed.

Over the single-PR size gate: decompose before implementation, for example (1) the Terraform sparse GSI and IAM index grant, (2) the per-incident state item and its store in incident core, with the incident status read, (3) the Start / Pause / Resume control, state display and periodic-draft label in the status-updates modal, (4) the sweep job. Single PRs off main, not a stack (behaviour changes; 3 and 4 are independent).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The first status update of an incident is never drafted automatically; it needs a responder's Draft press
- [ ] #2 Periodic drafting is off by default and starts for an incident only when a responder turns it on with an explicit control in the status-updates modal
- [ ] #3 While periodic drafting is on, a draft is prepared ahead of the latest approved update's next update time
- [ ] #4 One scheduled run covers every incident with periodic drafting on, runs on one replica at a time, and a failure on one incident does not stop the others
- [ ] #5 A responder can pause periodic drafting from the status-updates modal, and no periodic draft is made while it is paused
- [ ] #6 A responder can resume periodic drafting from the status-updates modal; on resume a draft is prepared from the messages since the latest update, or since the incident began when there is none
- [ ] #7 Periodic drafting is never paused or resumed automatically; the modal shows whether it is on or paused, who changed it and when
- [ ] #8 The on/paused state is stored as its own item in the incident's partition of the status-updates table, and listing an incident's status updates is unchanged
- [ ] #9 No periodic draft is made after a RESOLVED update has been approved
- [ ] #10 No periodic draft is made for a closed incident
- [ ] #11 Security and unknown-flag incidents are never drafted periodically
- [ ] #12 A periodic run with no new human messages since the latest update makes no model call
- [ ] #13 A periodic run never adds a second pending draft
- [ ] #14 No message is posted to the incident channel; the draft appears in the status-updates modal
- [ ] #15 A periodic draft is ready about 5 minutes before the latest approved update's next update time
- [ ] #16 A periodic draft is shown in the status-updates modal as prepared automatically with its time; no DM or other notification is sent
- [ ] #17 A pending draft made with Draft or Redraft is never replaced, and at most one periodic draft is prepared per approved update
- [ ] #18 Reopening a closed incident does not restart periodic drafting; a responder turns it on again
- [ ] #19 Any responder who can open the status-updates modal can turn periodic drafting on, pause it and resume it
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-144.5 (2026-10-09) changed the services this task builds on; read the description's Draft/Redraft and draft_status_update mentions through this note. draft_status_update and the overview Draft and Redraft buttons are gone. A responder now starts a draft with start_status_update_draft (no model call) and fills it with the form's Draft with AI, generate_status_update_draft(conversation_id, sequence, current=<base fields>, author, wording, instructions='', security_confirmed=False), which needs the pending draft at sequence, carries forward without a model call when nothing is new, and refuses security or unknown-flag incidents. A periodic run would start then generate (or get its own entry beside them); decide when planning.

Re-ground at pickup (TASK-145.4): the status-update code is the comms subdomain, features/incident/comms/ (plugin incident.comms). scribe/status_update.py is comms/service.py; the form, approval, history and prompt modules are comms/{form,approval,history,prompt}.py; action ids are incident.comms.status_update.*.

2026-10-14: TASK-152 grants <table arn>/index/* only for the audit trail, retry records and incidents tables; the GSI this task adds to sre_bot_incident_status_updates adds that table's index ARN to terraform/iam.tf in the same change. The store is on RecordStore after TASK-145.5.6, so the GSI is declared in its RecordTable.indexes with projection ALL (index reads return full items, TASK-145.5.4).

2026-11-06: TASK-186 moves comms modules: service.py -> service/draft.py (overview -> service/history.py), history.py -> service/publication.py, approval/form/prompt -> service/, ports.py -> interfaces.py, comms_profile/publisher -> domain.py. Re-ground comms path and line references at pickup.

2026-11-19 (human, #1877 review of TASK-25.10.2): the text-generation capability is named ai_writing: capabilities/ai_writing, Protocol AIWriter with is_available() and write(source, *, instructions, max_output_tokens=None), get_ai_writer(), error code AI_WRITING_UNAVAILABLE, log events openai_write_*. Its purpose is AI-written text only; any other AI use is a separate capability named for its purpose (plugin-architecture.md). Read 'text generation', TextGenerator and generate in this task as AI writing, AIWriter and write.

2026-12-01 (TASK-145.9.4.3): a periodic run passes no confirmation, so AC #11 holds under either [incident_core] security_incident_ai rule; under off the refusal is SECURITY_INCIDENT_AI_OFF.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-10-08 00:17
---
2026-10-08: found while working through the Stack H workflow (layer 10). Nothing in Stack H drafts automatically, so it has nothing to pause; this is not a Stack H gap. Reshaped: status updates always start with a person; periodic drafting is opt-in for each incident and can be paused or resumed only by a person, for channels that stay open after the fix (for example while waiting for the retro).
---

created: 2026-10-08 00:23
---
2026-10-08 (human): opt-in with an explicit control, off by default; the simplest trigger that handles many incidents in parallel (a scheduled sweep job is acceptable); on resume, draft from the messages since the latest update; closing the incident stops periodic drafting. Storage: the state is a separate per-incident item in the status-updates table, not on a StatusUpdate record or the legacy incidents table.
---

created: 2026-10-08 16:41
---
2026-10-08 (human, second session): status-update follow-ups deferred; the current feature is good enough. Settled: 5-minute lead time, no notification, periodic-draft label, human drafts win, one periodic draft per approved update, reopening needs a responder to turn it on again, any responder controls it. Kept the opt-in, manual pause/resume model over an on-by-default alternative.
---

created: 2026-10-09 14:09
---
Vocabulary after TASK-144 (human-first status updates; decisions/incident-management.md 2026-10-09): there is no overview Draft button. A responder starts an update with "New update" (a hand-written draft) and drafts or redrafts with the form's "Draft with AI" button, with or without instructions, shown only when text generation is configured. Read "the first draft is made only when a responder presses Draft" as "the first draft is started by a responder (New update or Draft with AI)". Read "Human drafts win: a draft made with Draft or Redraft" as "any pending draft whose origin is hand-written, model or model with instructions". The "Prepared automatically" label becomes the record's origin. "Press Draft or Redraft to refresh" means "Draft with AI". Security and unknown-flag incidents: only Draft with AI with confirmation reaches the model; a hand-written draft needs no confirmation.
---
<!-- COMMENTS:END -->
