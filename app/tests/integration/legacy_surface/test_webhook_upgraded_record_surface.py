"""The legacy webhook surfaces serve a record the instance upgrade job wrote exactly as before.

The record holds the job's attributes beside the legacy ones, seeded at the faked DynamoDB edge.
Requests enter through the route and the ``/sre webhooks`` list, as the pins do; assertions are the
HTTP answer, what Slack received and the stored active flag.
"""

import pytest

from tests.integration.legacy_surface.conftest import WEBHOOK_ID, WebhookAdminSurface, WebhookSurface
from tests.integration.legacy_surface.test_webhook_admin_surface import click, webhook_button

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("hook_type", ["alert", "info", None])
def test_webhook_route_posts_an_upgraded_records_message_as_it_posts_a_legacy_one(
    webhook_surface: WebhookSurface, hook_type: str | None
) -> None:
    webhook_surface.records.seed(hook_type=hook_type)
    legacy = webhook_surface.post({"text": "disk usage at 91 percent"})
    webhook_surface.records.seed(hook_type=hook_type, upgraded=True)
    upgraded = webhook_surface.post({"text": "disk usage at 91 percent"})

    assert (upgraded.status_code, upgraded.json()) == (legacy.status_code, legacy.json()) == (200, {"ok": True})
    first, second = webhook_surface.webhook_posts
    assert first == second


def test_webhook_route_refuses_an_inactive_upgraded_record(webhook_surface: WebhookSurface) -> None:
    webhook_surface.records.seed(active=False, upgraded=True)

    assert webhook_surface.post({"text": "x"}).status_code == 404
    assert webhook_surface.webhook_posts == []


@pytest.mark.parametrize("active", [True, False])
def test_webhook_admin_toggle_still_flips_an_upgraded_record(webhook_admin_surface: WebhookAdminSurface, active: bool) -> None:
    webhook_admin_surface.records.seed(active=active, upgraded=True)
    view = webhook_admin_surface.open("webhooks list")

    click(webhook_admin_surface, view, webhook_button(view, WEBHOOK_ID, reveal=False))

    assert webhook_admin_surface.records.is_active() is not active
