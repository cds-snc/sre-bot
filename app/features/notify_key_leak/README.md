# Notify key leak

The response to a leaked GC Notify API key (product area: incident response, [product-scope.md](../../../decisions/product-scope.md)).

`settings.py` owns the `[notify_api_key_leak]` table. The legacy webhook handler (`modules/webhooks/patterns/aws_sns_notification/api_key_detected.py`) and the host configuration phase read it too.
