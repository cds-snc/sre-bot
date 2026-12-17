# incident.response

The responders' subdomain while an incident is open (decisions/incident-management.md). It
rebuilds the legacy `modules/incident` surfaces one cutover at a time (TASK-145.7, 145.8).

## Commands

| Command | Does | Code |
| --- | --- | --- |
| `/sre incident status update <status>` | Changes the status of the channel's incident: the record, then the report's status line, the incident list's status cell and a notice in the incident channel. One private reply names the outcome and any write that was skipped or failed. | `entrypoints/slack.py`, `service/status.py` |
| `/sre incident roles manage` | Opens the roles modal (callback `incident.response.roles`): five user pickers, the incident commander and operations lead required, the communications lead, policy lead and postmortem owner optional, preselected from the record. The submission writes the five roles to the record, announces each role whose holder changed and rewrites the channel purpose's `IC: ... / OL: ...` line. | `entrypoints/slack_roles.py`, `service/roles.py` |
| `/sre incident roles`, `roles show` | The command's generated help (the `roles show` stub is retired). | `entrypoints/slack_roles.py` |
| `/sre incident close` and the stale notice's archive button | Closes the channel's incident and archives its channel: joins the channel, sets the status to Closed (the record, the report line, the list and a notice), posts the archived notice, archives the channel and sends one `incident_channel_archived` event. The button is `incident.response.archive` on a Block Kit notice; on an attachment notice already posted it is `archive_channel`, through the alias scoped to its `archive` value. Its texts are in the instance languages and order, since a button press names no locale (decisions/languages.md). | `entrypoints/slack_archive.py`, `service/archive.py`, `adapters/sentinel.py` |
| `/sre incident show` and its update modal | Opens the information modal on the channel's incident (callback `incident.response.show`): the report and Meet links, the five roles, severity, status, security flag and times, each changeable field with an Update button (`incident.response.update_field.open`). The button pushes a field modal (callback `incident.response.update_field`): a select, or one date-and-time picker for a time. The submission writes the record, posts a notice in the instance languages to the incident channel and refreshes the information modal; the status field goes through `change_status`. | `entrypoints/slack_show.py`, `entrypoints/slack_show_views.py`, `service/fields.py` |
| `/sre incident summarize [--since 2h] [--limit 100]` | Gives the invoker, privately, an AI-written catch-up summary of the channel's incident. A security incident is refused with a button (`incident.response.summarize_confirm`) that confirms that one request. | `entrypoints/slack_summary.py`, `service/summary.py` |
| `/sre incident status`, `status show` | The command's help. A bare valid status (`status Closed`, retired after 2025-11-01) answers a pointer to `status update` and changes nothing; TASK-145.13 deletes the pointer. | `entrypoints/slack.py` |

## Incident API

`GET /api/v1/incidents` lists the open incidents, most recently opened first, and
`GET /api/v1/incidents/{incident_id}` reads one, open or closed (`entrypoints/http.py`,
`service/read.py`).

- Both need the permission `incident.read`. A security incident also needs
  `incident.read_restricted`; without it the incident is left out of the list and answers the
  same 404 as an unknown one (decisions/incident-coordination.md).
- No role grants either permission by default, so every caller gets a 403 until a deployment
  maps a role to them in `[authorization]`.
- Pages hold `[incident_response] api_page_size_default` incidents, at most `api_page_size_max`.
- The answer names no person yet: the record holds bare Slack user ids.

## Status changes

`service/status.py` holds `change_status`, the one status engine. The slash command and
the archive and the update modal's status field call it.

- The record write is the commit point: a refused command check or a failed record write
  stops and nothing else is written.
- The report line, the list and the channel follow in that order. Each failure is logged
  (`incident_status_stage_failed`) and reported, never rolls the record back, and the next ones
  still run. Running the same status again repairs them.
- The notice goes to the record's conversation, only when the bot can write to it.

## Roles

`service/roles.py` holds `assign_roles`, the one roles engine; the modal's submission calls it.

- The record write (`IncidentStore.set_roles`, all five roles in one guarded write) is the
  commit point: a refused command check or a failed record write stops and nothing is posted.
- Then, only when the incident's conversation is writable, one announcement per role whose
  holder differs from what the modal showed, in role order, and the purpose's `IC: ... / OL: ...`
  line (`purpose_with_roles`: appended after a space and a newline, or replaced in place, cut to
  250 characters, as the legacy command wrote it). Failures are logged and told to the
  submitter privately, never roll the record back.
- What the modal shows is `read_incident_roles` (`core/api.py`): the record's roles, or for an
  incident with no role on the record the report's Drive properties `ic_id` and `ol_id` through
  the legacy-only `LegacyRolesReader`. Nothing writes those properties. The legacy upgrade job's
  roles step (TASK-145.7.12) backfills them into the record on the same condition, through the
  same reader, and TASK-145.13 deletes the reader and the read (`providers.legacy_roles_reader`).

## Show and update

`entrypoints/slack_show.py` registers `show`, the Update buttons and the field modal's
submission; `entrypoints/slack_show_views.py` builds the views; `service/fields.py` holds
`update_fields`.

- `show` answers in the invoker's language (matched by the language policy); the modal carries that locale in its private
  metadata (with the channel, never the incident, which each press and submission read
  fresh), and the private lines of the flow use it.
- A field change writes the record first: the status through `change_status`, the severity,
  the three times and the security flag through `IncidentStore.update_fields` (a severity
  change appends its `severity_changed` timeline entry). A time change then writes the incident's list row times (F to J, never its status; `IncidentListProjection.update_times`, an upsert that writes the full row only when the row is not yet keyed in K). Then the notice, in the instance languages and order
  since the channel is shared (decisions/languages.md), only when the channel is writable. A refused
  or failed record write, a lost guard and a skipped or failed follower are told to the
  submitter privately; nothing retries.
- A time is picked with one `datetimepicker`, which returns the instant itself, so no user
  time zone is looked up; the notice names it with a Slack date token.
- The information modal is refreshed from the incident as written. A refresh after the user
  closed it fails with `not_found`, an expected outcome logged at info.
- The security flag is a yes/no field anyone who passes the command check may change; a flip
  triggers nothing beyond the record and the notice (decisions/incident-management.md).
- Severity options are `none`, then `[incident_core] offered_severities` in order, one list
  (`severity_options`) shared with the declare form and read each time a form is rendered. A
  stored level outside it is shown and preselects nothing; a form already open keeps its levels.

## Archive

`service/archive.py` holds `archive_incident`; `/sre incident close` and the archive button call it.

- Find the conversation's incident (a refusal writes nothing and sends no event), join the
  channel (`IncidentConversation.join`: no call when the bot is a member), then `change_status`
  to Closed: the record write is the commit point.
- A failed join never stops the record: the incident is closed, the archived notice and the
  archive are skipped as `not_joined` and the reply says so.
- Then the archived notice and the archive; `incident_channel_archived` is sent once, only after a
  successful archive, through `adapters/sentinel.py` (`{event, message}` with the incident,
  conversation, user and time only; TODO(TASK-122): the audit capability's sink).

## Declare

`service/declare.py` holds `declare`; `entrypoints/slack_declare.py` serves it on Slack. It names
no platform: the caller passes a `DeclareRequest`, the ports (`DeclarePorts`, built by
`providers.declare_ports`; `chat` is `None` without a chat platform, and otherwise carries the
card projector), the `DeclarePolicy` from
`[incident_response]` and the texts (`DeclareTexts`; `entrypoints/slack_declare_texts.py` on Slack).

- The record first, under `incident_id_for(idempotency_key)`, with the declarer as incident
  commander: the commit point, never rolled back.
- Then the conversation (`service/conversation.py`, `ensure_conversation`: the five
  one-conversation rules) and its primary binding, who is on call for the placement's schedule
  (`PlacementScheduleLookup`, then the on-call capability), the report filed in the placement with
  its placeholders, the video call, the conversation's set-up, its bookmarks and pinned card, the
  invites, and last the list row, written whatever failed before it.
- A failed step leaves its reference empty and is reported in `Declared`; the declare continues.
- Running it again with the same key is the retry: a step whose reference is set is skipped and
  each one-time message is posted once (a claim per message through `Claims`); a report or video
  call the retry stores is shown on the card the first run posted, by refreshing it. One run per
  incident at a time: a second is refused with `DECLARE_IN_PROGRESS`.
- Invites, each account once: the declarer, the on-call people (by account, or by email through
  `IncidentConversation.account_ids_for`), the security group for a security incident, the policy
  group when policy help is asked and the Notify management group for the Notify placement, each
  group only when its id is configured. A missing schedule or a failing source invites nobody on
  call and replies `on_call_unavailable` under the card.
- The first status is `[incident_response] initial_status` (Open or In Progress, default Open).
- Each post to a conversation is rendered in that conversation's languages
  (`ChatSurface.languages`, the instance language policy); the announcement channel has its own.
- The incident card (`service/card.py`, decisions/incident-management.md): `ChatSurface.cards` is
  the `CardProjector`, and declare adds the report, video call and source alert bookmarks and the
  canvas, then posts one card, its only post in the conversation. `ensure` returns
  the binding's stored card, or, under the claim `incident:card:<incident id>:<binding key>`, finds
  the bot's own tagged card (`find_own_message`, at most `card_lookup_messages` newest messages)
  before posting (a failed lookup posts nothing; the next `ensure` looks again), pins it (a failed pin, a missing `pins:write` included, is logged as
  `incident_card_pin_failed`) and stores it with `set_binding_card`. The on-call notice becomes the
  card's first thread reply. `entrypoints/slack_card.py` lays the card out and acknowledges its link
  buttons (`incident.response.card.report`, `incident.response.card.meet`); labels go through
  `entrypoints/slack_labels.py`'s `capped_label`, as do the stale notice's buttons.
- The card's refresh (`CardProjector.refresh`, built by `providers.card_projector`; the entry
  points get it from `entrypoints/scope.py`'s `incident_card_scope`):
  status (`change_status`, the close included), fields (`update_fields`) and roles (`assign_roles`)
  rebuild every active card from the record after their write, then post their notice as a reply
  under the primary card, or on their own when there is none. The refresh reads the record again
  and renders again while the card would differ, at most `card_refresh_attempts` (default 3), and
  logs `incident_card_refresh_unsettled` past it. `CardRefresh` says whether every card was seen to
  show the record; a refused edit, a failed re-read, running out of attempts or a deleted card not
  posted again is the change's failed `card` stage, and the notice still replies under the card. A card Slack answers as not found is posted again
  under `incident:card:<incident id>:<binding key>:<deleted message id>` and replaces the stored
  one; an archived or frozen conversation is left as it is (`incident_card_not_writable`). The
  close renders the card closed before archiving; the private-channel reminder stays top-level.
- The card's buttons (`entrypoints/slack_card_actions.py`): Roles (`incident.response.card.roles`),
  Status (`.status`), Severity (`.severity`) and Details / Détails (`.details`) carry the incident's
  id and open the roles modal, that field's update modal on its own, or the information modal, in
  the clicker's language (`SlackReplySender.user_locale`, `users.info` with `include_locale`, else
  the instance's first language). The incident is found from the channel as the commands find it
  (`scope.find_card_incident`); a channel now bound to another incident is refused with the
  command's `not_an_incident` line. A closed card shows only its link buttons and Details.

Slack (`entrypoints/slack_declare.py`, views in `slack_declare_views.py`):

- `/incident <name>` (a host root command) opens a loading view on the trigger, then the form
  (callback `incident.response.declare`): name, product (the report placements), severity (the
  same options), security and policy-help questions, the handbook link. Its locale button
  (`incident.response.locale`, legacy alias `incident_change_locale`) re-renders it in the other
  language, keeping the name.
- The submission is validated before its single ack (the name's field error in the instance
  languages), then declared with the view id as idempotency key. The success view opens on the
  submission's trigger; a refused record or a missing channel is told to the declarer in a direct
  message; a failed later step posts a warning in the incident channel.
- `service/alert_triage.py` contributes the triage actions to alerts the webhooks capability posts
  (`incident.response.alert_call`, `incident.response.alert_ignore`); dark until TASK-37.4.3.
- The alert buttons (`incident.response.alert_buttons`, legacy alias
  `handle_incident_action_buttons` for alerts posted before it): `call-incident` opens the
  form named after the alert with its channel and message, which become the source alert;
  `ignore-incident` claims the message (`incident:alert_ignore:<channel>:<ts>`), counts one
  acknowledgement on the first press (`AlertAcknowledgements`, `adapters/alert_acknowledgements.py`
  over the webhooks table; approximate, decisions/webhooks.md section 8; TODO(TASK-37.6.2)), and
  replaces the buttons with who ignored it.
- Each handler sends its Sentinel event (`incident_called`, `call_incident_button_pressed`,
  `ignore_incident_button_pressed`) with ids only, through `ResponseEventSink`.

## Stale nudge

`service/nudge.py` holds `nudge_stale_incidents`; `response/plugin.py` registers it as the leased
daily job `notify_stale_incident_channels`, and `entrypoints/slack_nudge.py` renders the notice and
answers its ignore button.

- Candidates are the open records declared more than `stale_after_days` ago whose conversation the
  bot can join and where no person posted within that window. An archived conversation, or one the
  bot cannot join, is skipped; an unread activity is a failure, never silence.
- Each post is claimed first (`incident.response:stale_nudge:<incident id>:<UTC date>`), so a second
  run posts nothing. A completed claim lives `[coordination] record_ttl_seconds` (an hour by
  default), so the claim covers replicas and retries of one day's run, not a second schedule
  hours later. A post that may have landed keeps its claim; a refused one frees it.
- One incident's failure is logged and does not stop the run. A failed listing raises to the
  scheduler's error boundary.
- The notice is posted in the conversation's shared languages with three buttons: archive and ignore
  are this plugin's, schedule is `incident.postmortem.schedule` (`common/vocabulary.py`), shown only
  while `incident.postmortem` is enabled (the host's `EnabledPlugins`).
- Ignore replaces the notice with who ignored it, in the instance languages. It delays nothing; the
  next run nudges again while nobody posts. Attachment notices already posted reach it through the
  `archive_channel` alias scoped to `ignore`.
- Sentinel gets `sent_stale_channel_notification` after a post and `incident_channel_archive_delayed`
  after an ignore, ids and times only.
- `[incident_response]`: `stale_nudge_schedule` (UTC), `stale_after_days`, `stale_nudge_lease_ttl_seconds`.

## List rebuild

`service/list_rebuild.py` holds `rebuild_incident_list`; `response/plugin.py` registers it as the
leased daily job `incident_list_rebuild` unless `list_rebuild_mode` is `off`, and
`entrypoints/list_rebuild.py` runs it in the job's service scope. The incident list sheet is a
projection people read and never edit (decisions/workplace-systems.md rule 5).

- The run reads every incident with `IncidentStore.read_all` (capped by
  `[incident_core] full_read_max_items`; over the cap the run fails and writes nothing), keeps the
  Slack incidents in declared order, and hands them to `IncidentListRebuild`.
- The sheet keeps every row in its position: a row is found by the incident id in column K, or,
  with K empty, by an id in column F (rows written before the key moved to K; the id moves to K),
  or, for a legacy row with neither, by its channel in column E, and rewritten only when a cell
  differs.
  Missing incidents are appended, duplicates cleared. A row the run cannot key to a record (a hand
  edit, a deleted record) is left as it is and listed. Rows of unreadable or non-Slack incidents are
  kept.
- `apply` stages the rows in a hidden tab, reads them back, then swaps them into `Sheet1` in one
  atomic `spreadsheets.batchUpdate` that also formats the written rows' times as the bot writes
  them (F-H `yyyy-mm-dd hh:mm`, I-J `[h]:mm`, so the next run reads them back equal) and deletes
  the staging tab. It refuses to write when the
  plan would append while unmatched rows remain, since such a row may be the old copy of the
  appended one; `dry_run` plans and writes nothing.
- Each run logs one `incident_list_rebuild_report` event: mode, outcome, failures, counts of rows
  keyed, found by an id in F, found by channel, planned, appended, cleared and unmatched, and changed cells per column.
  It logs at error level when the run failed or was refused.
- `[incident_response]`: `list_rebuild_mode` (`off`, `dry_run`, `apply`; default `off`),
  `list_rebuild_schedule` (UTC, default `07:00`), `list_rebuild_lease_ttl_seconds`.

## Timeline capture

`service/capture.py` holds `capture_message` and `remove_message`; `entrypoints/slack_capture.py`
calls them for a floppy-disk reaction added or removed (`reaction_added`, `reaction_removed`). Any
other emoji is only acknowledged.

- The incident is found by its record, so a conversation without one does nothing and calls no
  Slack API. A capture is the exact reacted-to message, a thread reply included.
- The timeline record is written (or removed, by key and with no read) first: a failed record write
  stops. The report's timeline follows; its failure is told to the person who reacted and never
  rolls the record back. An incident without a report skips that step and says so.
- A delivery is claimed on its event id (`incident.response:timeline_capture:<event_id>`), completed
  when it ends and freed when it fails, so a redelivered capture never brings back a removed entry.
- A bot post without a user is saved under its bot name, an author without a real name under the user
  id, and a message that holds no text under its link.
- Whoever reacted gets one private notice in the instance languages when the change failed, could not
  be confirmed (a timeout, or an error the ports do not classify), skipped the report, or could not be
  looked up. Look for `incident_capture_step_failed`, `incident_capture_lookup_failed`,
  `incident_capture_notice_failed` and `incident_timeline_update_failed`.
- Delivery is not durable: recover a missing entry from Slack and the document's version history.

## Summarize

`service/summary.py` holds `summarize_incident_conversation`, `service/prompt.py` its prompt;
`entrypoints/slack_summary.py` is the command and `slack_summary_views.py` its replies (catalogue
`incident_summary`).

An AI-generated catch-up summary of the channel's incident, for someone jumping into it.

### What it does

Resolves the incident with the command check (`find_incident_for_conversation`): a channel
that is not an incident, a channel of several incidents, an unreadable record and a failed
lookup are each answered privately, and nothing is read.

A security incident, or one whose flag cannot be read, then waits for the responder: the core
security guard (`check_security_confirmation`) refuses before any message is read, and the
private refusal carries a "Summarize anyway" button. A press confirms that one request and is
never remembered; the guard logs it (`incident_security_confirmed`: the incident, the user and
`summarize`). The press replaces the refusal with "Summarizing…", so there is nothing left to press,
then with the result. Each message's button summarizes once: the press claims the message (channel and
`message_ts`, `incident:summarize_confirm:...`), so a repeat press from a double click or another client
is acked and sends nothing; a returned outcome completes the claim and an unhandled error releases it. The button's value holds only the window, the limit and the locale, read
again as untrusted (anything unreadable is the default); the channel and the user are Slack's,
and the command check runs again. A legacy incident stored without the flag is not a security incident.

With `[incident_core] security_incident_ai = "off"` the same refusal has no button, and a press of
an older button is refused and replaced by the notice (`SECURITY_INCIDENT_AI_OFF`,
`incident_summary_security_ai_off`).

Reads the transcript of the record's conversation, whichever channel of the incident the command
ran in (recent channel history with
author display names resolved, without this bot's own posts and Slack system
events), builds a time-stamped transcript, and asks the
AI writing capability's `AIWriter` (OpenAI, see
`app/capabilities/ai_writing/`) to produce a concise, factual summary: what is
happening, current status, actions taken, and next steps. The summary is
returned **ephemerally** — only the person who ran
the command sees it, so it never adds noise to the incident channel. Replies are in the
invoker's reply languages; with several, the bot's lines appear in each and the AI text once.

### Keeping "current status" current

An incident channel can span weeks, and an early message ("the WAF block is
working") is often overtaken by a later one ("block PK at the WAF again").
So the model is given:

- a `Current time: YYYY-MM-DD HH:MM ZZZ` line above the transcript;
- every transcript line prefixed with its time, `[YYYY-MM-DD HH:MM ZZZ]`, in
  `[incident_core] time_zone` — the same format the draft uses (a message
  without a time has no prefix);
- instructions that later messages supersede earlier ones, that current status
  comes from the latest messages and says when it was last confirmed, that
  lifted or completed measures are past tense, and that unanswered questions
  are named.

### Usage

```
/sre incident summarize                      # since channel creation, up to 750 messages (defaults)
/sre incident summarize --since 30m           # last 30 minutes
/sre incident summarize --since 2h           # last 2 hours
/sre incident summarize --since 90m --limit 100
/sre incident summarize --since 1d --limit 300
```

- `--since` — how far back to summarize: `30m`, `2h`, `1d` (a bare number is
  treated as hours). Omitted → the incident channel's creation time (falling
  back to `summary_default_since_hours`, 24h, if the channel start
  cannot be determined).
- `--limit` — maximum messages to include. Omitted/invalid → default (750);
  both capped at `summary_max_history_limit` (1000).

### Settings

`[incident_response]`: `summary_history_limit` (750), `summary_max_history_limit` (1000, the cap on
`--limit` and on the default), `summary_default_since_hours` (24, when the channel's start is unknown) and
`summary_max_output_tokens` (3000). The zone of the transcript and current-time lines is
`[incident_core] time_zone` (`America/Toronto`); an unknown zone fails boot.

AI writing is optional here: when it is not configured the reply says so, nothing is read and no
model is called. The plugin declares no AI writing requirement.

OpenAI credentials and the model are **not** configured here: the key and
endpoint belong to the vendor client (`OPENAI__API_KEY`, `[openai.tenant]
base_url`) in `app/integrations/openai/settings.py`, and the model to the AI
writing capability (`[ai_writing] model`) in `app/capabilities/ai_writing/settings.py`.

### Required Slack scopes

The bot must be able to read channel history and look up users:

- `channels:history` (public channels) / `groups:history` (private channels)
- `users:read`

`[incident_response] security_incident_conversation = "private"` also needs `groups:write` (create,
invite, archive) and `groups:read`.

The bot must be a member of the channel (or have `channels:history` via an
appropriate install). After changing scopes, reinstall the app and restart the
bot so the Web API client picks up the new token.

## Layout

- `plugin.py`: the entry point `incident.response` (requirements, the new-incident policy
  check, the status, roles, close, show and summarize commands, the archive and summary confirmation buttons, the update modal, the
  `incident_response` and `incident_summary` catalogues,
  the legacy upgrade job, the stale nudge and list rebuild jobs).
- `entrypoints/slack.py`: the status commands and the registration; `entrypoints/slack_roles.py`:
  the roles command and modal; `entrypoints/slack_archive.py`: close and the archive button;
  `entrypoints/slack_show.py` and `slack_show_views.py`: show and the update modal;
  `entrypoints/slack_summary.py` and `slack_summary_views.py`: summarize and its confirmation button;
  `entrypoints/list_rebuild.py`: the list rebuild job's run; `entrypoints/scope.py`: the service scope they open and the language policy. Every post to
  the incident channel (status, field and archived notices, role announcements) is in the
  channel's shared languages, in order; replies and modals come from `locales/` in the invoker's
  language, or the instance languages when the payload names none (decisions/languages.md).
- `service/status.py`: `change_status`; `service/fields.py`: `update_fields`; `service/roles.py`:
  `assign_roles`; `service/archive.py`: `archive_incident`; `service/declare.py`: `declare`;
  `service/conversation.py`: `ensure_conversation`;
  `service/capture.py`: `capture_message` and `remove_message`;
  `service/nudge.py`: `nudge_stale_incidents`;
  `service/list_rebuild.py`: `rebuild_incident_list`;
  `service/summary.py`: `summarize_incident_conversation`.
- `interfaces.py`: `ArchiveEventSink` and `ArchivedEvent`, and `ResponseEventSink`,
  `adapters/sentinel.py` implements both; `AlertAcknowledgements`,
  `adapters/alert_acknowledgements.py` implements it;
  `Claims` (async claims), `adapters/claims.py` implements it over the `IdempotencyStore`;
  `DeclareTexts`, the declare's words, which the cutover's entry points render.
- `providers.py`: the core report, transcript reader, list projection, conversation, video call, placement schedule
  lookup and legacy roles reader, the on-call lookup, claims over the scope's conditional-write
  store, the AI writer, the summary policy, the capture ports, the declare policy and ports, the alert acknowledgements, the list rebuild ports, and the archive and declare
  event sinks, the services use; tests substitute them here.
- `settings.py`, `legacy_upgrade_job.py`: see the umbrella README.
