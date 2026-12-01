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
- `entrypoints/jobs.py`: the leased sweeper job (built, not registered yet).
- `domain/instance_upgrade.py` and `entrypoints/instance_upgrade_job.py`: the leased job that brings legacy webhook records to the instance shape (off by default; run procedure below).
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
- **Runs so far.** Production: applied 2026-12-01, off since (123 records, one run).
- **Rerun.** The legacy create writes records without the marker until it is deleted, so run the job
  again before the instances are assigned a protocol, before the management API lists them (it reads
  by `instance_ref`) and after the legacy create is gone; confirm a complete run before the job is deleted.

## Classification

generic

## Feature consumers

- features.incident.response
