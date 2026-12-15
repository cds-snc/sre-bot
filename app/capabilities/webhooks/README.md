# Webhooks

Turns inbound webhook deliveries from senders that cannot hold an identity (AWS SNS, third-party services, legacy Slack-shaped callers) into typed events (`InboundEvent`) that features consume, and posts them to their destinations. Which delivery is which event, and how it reads, is provisioned content: sender kinds under `<content root>/webhooks/sender-kinds/` (decisions/webhooks.md).

- `domain/`: the events, sender kinds and instances, and the pure engines: matching (`kinds.py`), extraction with singular JSONPath (`extraction.py`), Liquid rendering with per-language bot wording (`rendering.py`), the interpret stage (`interpret.py`), the email finder (`mentions.py`) and value hygiene (`values.py`).
- `schemas.py`: the sender-kind file model, registered as the `webhooks/sender-kinds` content kind. The shipped kinds are `app/content/webhooks/sender-kinds/`, with examples under `app/content/examples/`.
- `domain/extensions.py` and `hookspecs.py`: the extension point. A feature returns its `EventConsumer` values (by event type) from `register_webhook_consumers` and its `EventHandler` values (by id) from `register_webhook_handlers`; `service.py` validates them once at startup into `WebhookExtensions`. An action a consumer offers has an id starting with its plugin's entry-point name.
- `domain/messages.py` and `interfaces.py`: the platform-neutral message intents and the `ChannelPoster` port, one poster per workplace system.
- `adapters/slack.py`: the Slack poster: Block Kit layout, escaping, limits measured on escaped text, capped mention lookups. `providers.py` builds it; only entrypoints and jobs import `providers.py`.
- `locales/`: the bot's own wording (the fallback header), en-US and fr-FR, read through the `Translator` contract.
- `entrypoints/http.py`: `POST /hook/{webhook_id}` (built, not mounted yet): instance lookup, media type, a body cap per protocol, verify and decode, persist, inline processing, and the responses table. `entrypoints/http_aws_sns.py` and `http_legacy_slack_json.py` are the wire protocols; `domain/strict_json.py` parses every body strictly (RFC 7493).
- `adapters/aws_sns.py`: SNS certificate fetches and subscription confirmations on async httpx (SNS hosts only, no redirects), with a bounded certificate cache.
- `domain/inbox.py`, `store.py` and `service.py`: the durable inbox on the records contract. The item's conditional insert is the delivery dedupe; transitions are guarded on state and owner; each finished target is recorded so a retry repeats none; `WebhookProcessor` persists, processes inline within the deadline and sweeps due items.
- `domain/admin.py`, `WebhookAdminService` in `service.py` and `providers.build_webhook_admin`: the control plane. Reads (`InstanceRecord`, never the URL token; an unknown state, auth tier, protocol or revision is named in `unreadable` and refuses every write), a listing paged in memory with an opaque token, updates with a field mask, disable and enable (writing `state`), the delivery list and replay. Every write is guarded on `revision` with a per-call `last_write_id`, and every write and refusal is one audit event through `capabilities.audit.api`.
- `entrypoints/http_admin.py`: the control plane's HTTP binding, mounted by `register_routes` under the `webhook-admin` tag. Every route authenticates the caller and requires `webhooks.admin` (declared by `register_permissions`: role, write, not privileged), so it answers 403 to everyone until a role grants it.

  | Method | Path | Does |
  | --- | --- | --- |
  | GET | `/api/v1/webhooks` | One page of instances (`page_size`, `page_token`) |
  | GET | `/api/v1/webhooks/{instance_ref}` | One instance, with its `ETag` and `etag` field |
  | GET | `/api/v1/webhooks/{instance_ref}/observations` | What the legacy route observed |
  | PATCH | `/api/v1/webhooks/{instance_ref}` | Writes the fields present; `If-Match` required (428 absent, 412 false, `*` any) |
  | POST | `/api/v1/webhooks/{instance_ref}/disable`, `/enable` | Writes `state`; `If-Match` checked when sent |
  | GET | `/api/v1/webhooks/{instance_ref}/deliveries` | The last deliveries (`limit`), never a payload |
  | POST | `/api/v1/webhooks/{instance_ref}/deliveries/{delivery_id}/replay` | Makes a dead or render_failed delivery due now |

- `entrypoints/jobs.py`: the leased sweeper job (built, not registered yet).
- `entrypoints/sender_groups_job.py`: the per-replica refresh of the organisation's sender accounts, registered when an account group is listed (SNS sender accounts below).
- `domain/instance_upgrade.py` and `entrypoints/instance_upgrade_job.py`: the leased job that brings legacy webhook records to the instance shape (off by default; run procedure below).
- `domain/observation.py` and `observe_delivery` in `service.py`: what a delivery the legacy route answered showed, recorded on its instance (transitional; section below).
- `settings.py`: the `[webhooks]` limits, the per-attempt platform timeout, and the ingest bounds (body caps, deadlines, leases, inbox retention, retries, SNS replay bound and fetches).

## Instance upgrade run procedure

The job writes each legacy record's `instance_ref`, `auth_tier`, destination and `record_version` 1
(decisions/webhooks.md section 10; decisions/incident-management.md, Legacy data upgrade). It never
writes `state`, an owner, a protocol, sender kinds or topics, so an upgraded record stays on the
legacy path and the legacy on/off switch keeps working. It ships with `[webhooks] upgrade_mode = "off"`.

- **Where it runs.** `[scheduler] enabled` must be true. One replica runs it every
  `upgrade_interval_minutes` (30) under a lease of `upgrade_lease_ttl_seconds` (900); the first run
  is one interval after a task starts, so every deploy restarts the wait: to read a report sooner, the
  pull request that sets the mode also lowers the interval. `upgrade_max_items` (1000) caps the read.
- **Dry run, then apply, per environment.** A pull request sets the mode in that environment's file
  (production: `config/production.toml`, shipped by the deploy workflow, never a console change).
  Read the report before the second pull request sets `apply`:
  `aws logs filter-log-events --region ca-central-1 --log-group-name /ecs/sre-bot-app --filter-pattern '"webhook_instance_upgrade_report"' --start-time $(( ($(date +%s) - 7200) * 1000 )) --query 'events[].message' --output text`.
- **Report keys.** `mode`, `outcome`, `failures`, `cap`, `scanned`, `already_upgraded`, `to_upgrade`,
  `upgraded`, `guard_lost` (changed since the read, retried next run), `pending` (planned and not
  written), `unreadable` (creation time and attribute), `tenant_check` and `tenant_error`. No key
  holds a webhook id, a channel or a user. Record counts only.
- **A blocked run.** An unreadable record, an unverified Slack tenant or a read past the cap fails
  the run before its first write, logged at error, so the error alarm fires on every run. Set the
  mode to `off`, fix the record by hand, then dry run again.
- **After the apply.** A run is complete when an `apply` report shows `outcome` succeeded, no
  `failures` and `pending` 0 (a failed read also reports `pending` 0). A pull request then sets the mode back to `off`:
  one record the job refuses (the legacy create accepts a spaces-only name) fails every run while
  the mode is on. A developer switches it on for themselves with `WEBHOOKS__UPGRADE_MODE` in `app/.env`.
- **Runs so far.** Production: applied 2026-12-01, off since (123 records, one run); dry run on
  again from 2026-12-10 (123 scanned, 0 to upgrade) as a guard until the management API is lit; then
  apply only if a report shows records to upgrade, then off. Read production with
  `env -u AWS_ENDPOINT_URL_DYNAMODB` in the devcontainer, or the counts come from the local table.
- **Rerun.** The legacy create writes records without the marker until it is deleted, so run the job
  again before the instances are assigned a protocol, before the management API lists them (it reads
  by `instance_ref`) and after the legacy create is gone; confirm a complete run before the job is deleted.

## Delivery observations

The legacy route, after answering a delivery it classified, records on the instance record what the
delivery showed, so the protocol is learned from traffic (decisions/webhooks.md section 10). It is a
transitional writer outside `WebhookAdmin`, deleted with the legacy route.

- **What is recorded.** One attribute per fact, `observed_<shape>_<media>`, holding the time it was
  first seen: shape `aws_sns`, `slack_json`, `text` (the `{"text": ...}` body) or `access_request`;
  media the Content-Type mapped to `json`, `text`, `form`, `absent` or `other`. SNS deliveries add their
  topic to `observed_topic_arns` (at most `observation_max_topic_arns`, 10), under
  `observed_topic_revision`. Never a payload value, the raw header, the URL token or an address.
- **What is not.** Unknown, inactive and refused deliveries, and any delivery the route answers with
  an error, a Slack failure included: the shadow run records refusals.
- **When.** After the answer, in the request's background tasks: one read per delivery and a guarded
  write only when something is new. At most `observation_max_in_flight` (4) run at once; a delivery
  that finds them busy is not observed, so a slow store never takes the route's workers.
- **Logs.** `webhook_delivery_observed` (INFO: `instance_ref`, `fact`, `topic_added`) on a write;
  `webhook_observation_failed` (WARNING) when the store fails, the delivery having been answered.
- **Reading them.** Read only, run by a human (in the devcontainer, prefix
  `env -u AWS_ENDPOINT_URL_DYNAMODB`); the filter drops the `id` attribute, the URL token:
  `aws dynamodb scan --region ca-central-1 --table-name webhooks --output json | jq '[.Items[] | {instance_ref: .instance_ref.S, name: .name.S, observed: with_entries(select(.key | startswith("observed_")))}]'`.
  An instance with no `observed_*` attribute has sent nothing since the observation shipped.

## SNS sender accounts

AWS SNS subscriptions and notifications are accepted only from the organisation's AWS accounts
(decisions/security.md Webhooks, INF-039). The list is `[webhooks] sns_sender_accounts` in the
environment's configuration file (`app/config/production.toml`), plus the organisation's accounts by
account group when groups are listed (below); ci and local list neither, so they refuse every
subscription.

- **What it does.** A `SubscriptionConfirmation` or `UnsubscribeConfirmation` whose `TopicArn` names an
  unlisted account answers 403 and fetches nothing, in either mode. A notification from one is
  delivered and reported under `sns_sender_account_mode = "report_only"` and answers 403 under
  `"enforce"`. The Notify leaked-key handler revokes only for a listed account, in either mode. The
  legacy route and the pipeline's SNS entry point apply the same floor; on the pipeline an instance
  whose `topic_arns` is set accepts its own topics only, whatever their account, and while it is empty
  a kind's handler runs only for a listed account (`webhook_handler_skipped` on the `security_audit`
  logger, reason `sender_unlisted`).
- **Signals.** Each unlisted message logs `webhook_sns_sender_unlisted` (WARNING, logger
  `security_audit`: `verdict`, `message_class`, `account`, `instance_ref`, `mode`) from either entry
  point; on the legacy route the ops channel also hears of each (instance, account) pair once while the process remembers it (`sns_unlisted_sender_memory`
  pairs, least recently seen forgotten first, then reported again). A confirmed or ended subscription is an audit
  record (`webhooks.subscription.confirm` or `.delete`, surface `webhook`) in the audit table.
- **Listing an account.** An owner asks in the SRE channel, naming the account and the topic. Check the
  account belongs to the organisation (AWS Organizations, or the account's owner team), then open a pull
  request adding the 12 digits to `sns_sender_accounts` in `app/config/production.toml`; the list is
  sorted, an account id is not secret (decisions/configuration.md). Once it deploys, the owner
  re-requests the subscription confirmation from the SNS console (Subscriptions, Request confirmation),
  since the refused one was never fetched. Personal sandbox accounts are listed only when their owner asks.
- **Account groups.** `sns_sender_account_groups` lists AWS organisational unit ids, or the
  organisation's root id to take every unit (never names); the active accounts under them, at any depth,
  join the list without a pull request per account. `sns_sender_excluded_account_groups` leaves a unit
  and everything beneath it out: exclude the sandbox unit when an included one holds it, and list a
  sandbox account that needs webhooks by itself in `sns_sender_accounts` (the configured list holds it
  whatever group excludes it). The ids map the organisation, so they are non-public values that no file
  holds (decisions/configuration.md; `base.toml` keeps both keys empty, and a value there fails boot):
  each is a JSON list in an SSM parameter, read at the next deploy. A parameter still holding
  terraform's placeholder is not a JSON list and fails boot, so set both before a deploy reads them,
  with the ids in place of the placeholders:

  ```zsh
  aws ssm put-parameter --region ca-central-1 --overwrite --type SecureString \
    --name /sre-bot/WEBHOOKS__SNS_SENDER_ACCOUNT_GROUPS --value '["<root or unit id>"]'
  aws ssm put-parameter --region ca-central-1 --overwrite --type SecureString \
    --name /sre-bot/WEBHOOKS__SNS_SENDER_EXCLUDED_ACCOUNT_GROUPS --value '["<unit id>", "<unit id>"]'
  ```

  `[]` lists no group. Never name a unit beside its id in a pull request, a task or a log line. With a group listed, each replica reads the organisation through
  `capabilities.cloud_accounts` every `sns_sender_groups_refresh_minutes` (15), the first time one
  interval after it starts; until then, and once `sns_sender_groups_max_age_minutes` (360) pass without
  a good read, the configured list stands alone. It needs `[scheduler] enabled` and the organisations
  role.
- **Reading the refresh.** Each run logs `webhook_sns_sender_groups_refresh`: `outcome` (`ok` at INFO;
  `unauthorized`, `failed`, or `stale` when the run dropped a read past its age, at WARNING),
  `account_count` (the organisation accounts the floor adds after the run) and `error_code`, never an
  id. Logs Insights on `/ecs/sre-bot-app`:
  `fields @timestamp, outcome, account_count, error_code | filter event = "webhook_sns_sender_groups_refresh" | sort @timestamp desc`.
- **Finding refusals.** CloudWatch Logs Insights on `/ecs/sre-bot-app`:
  `fields @timestamp, verdict, message_class, account, instance_ref | filter event = "webhook_sns_sender_unlisted" | stats count() by account, instance_ref, verdict`.
- **Enforcing.** Once the report shows no unlisted notification for a soak the owner agrees, a pull
  request sets `sns_sender_account_mode = "enforce"` in `production.toml`.

## Classification

generic

## Feature consumers

- features.incident.response
