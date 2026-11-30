"""The webhook handler: opens a service scope for one delivery and calls the response."""

from capabilities.webhooks.api import EventContext, InboundEvent, Notification
from contracts.operations import OperationResult
from features.notify_key_leak import providers
from features.notify_key_leak.domain import MESSAGE_FIELD

HANDLER_ID = "notify_key_leak.revoke"


class NotifyKeyLeakHandler:
    """What the ``api-key-detected`` sender kind names; it runs from the inbox item."""

    @property
    def handler_id(self) -> str:
        """The id sender kinds name."""
        return HANDLER_ID

    async def handle(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        """Respond to the report in the event's message field."""
        text = event.data.attributes.get(MESSAGE_FIELD) if isinstance(event.data, Notification) else None
        with context.service_scopes.create_scope() as services:
            return await providers.key_leak_response(services).respond(text, context)
