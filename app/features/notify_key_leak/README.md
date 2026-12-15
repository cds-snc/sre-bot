# Notify key leak

The response to a leaked GC Notify API key (product area: incident response, [product-scope.md](../../../decisions/product-scope.md)): ask GC Notify to revoke the key, then announce the outcome in the channel of `[notify_api_key_leak] channel_id` with a mention of the on-call group.

It registers one handler, `notify_key_leak.revoke`, through the webhooks extension point ([webhooks.md](../../../decisions/webhooks.md) 5a). The `api-key-detected` sender kind names it, so disabling this plugin while that kind is in the content root fails boot naming the kind.

- **Once per confirmed outcome.** Notify's revoke endpoint has no idempotency key and emails the key's owners on every call, so each confirmed outcome and each announcement is recorded as a step on the inbox item. A retry or a replay repeats none of them; an attempt that ended before its step was recorded runs again.
- **The key is never kept or shown.** No log, exception, result, step or announcement carries it. The kind is `sensitive`: the stored payload is dropped once the item is done, and kept while it can still be retried or replayed.
- **Outcomes.** Revoked, already revoked and not found are done once announced. A timeout, 429 or 5xx is announced once and retried. A refused revocation (401, 403, another 4xx, no Notify tenant) and a report that cannot be read are announced once and dead-lettered: fix the cause, then replay the item.
- **Not found is not "already revoked".** Notify answers 201 for a revocation and 200 for the rest: `{"result": "already_revoked"}` when the key had expired, and `{"result": "ok"}` for any failed lookup, so someone checks that key in GC Notify.

`settings.py` owns the `[notify_api_key_leak]` table. The host configuration phase reads it, and so does the legacy webhook handler (`modules/webhooks/patterns/aws_sns_notification/api_key_detected.py`) until it is deleted. GC Notify is optional: the plugin declares no requirement.
