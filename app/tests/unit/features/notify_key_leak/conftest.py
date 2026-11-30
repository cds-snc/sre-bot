"""Isolation and builders for the Notify key-leak tests.

``_isolation`` (autouse) removes every NOTIFY_API_KEY_LEAK__* variable and clears the cached
slice. The leaked key is one well-formed fixture whose last part, ``SECRET``, tests search for.
"""

import os
from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest

from capabilities.webhooks.api import EventContext
from contracts.operations import OperationResult
from contracts.workplace import WorkplaceSystem
from features.notify_key_leak.domain import Announcement, LeakReport, Revocation
from features.notify_key_leak.settings import get_notify_api_key_leak_settings

SERVICE_ID = "11111111-2222-3333-4444-555555555555"
SECRET = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
KEY = f"gcntfy-my_test-key-{SERVICE_ID}-{SECRET}"
LOCATION = "https://github.com/example-org/example-repo/blob/main/.env"


def message(*, token: str = KEY, kind: str = "cds_canada_notify_api_key", source: str = "commit", url: str = LOCATION) -> str:
    return f"API Key with value token='{token}', type='{kind}' and source='{source}' has been detected in url='{url}'!"


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in tuple(os.environ):
        if name.startswith("NOTIFY_API_KEY_LEAK__"):
            monkeypatch.delenv(name)
    get_notify_api_key_leak_settings.cache_clear()
    yield
    get_notify_api_key_leak_settings.cache_clear()


@dataclass
class Steps:
    """A step log that records in memory, or refuses every write."""

    recorded: set[str] = field(default_factory=set)
    refuses: bool = False

    @property
    def steps(self) -> frozenset[str]:
        return frozenset(self.recorded)

    async def record(self, name: str) -> bool:
        if self.refuses:
            return False
        self.recorded.add(name)
        return True


def context(steps: Steps) -> EventContext:
    return EventContext(item_id="webhooks:ref-1:m-1", service_scopes=object(), step_log=steps)  # type: ignore[arg-type]


@dataclass
class Revoker:
    results: list[OperationResult[Revocation]] = field(default_factory=list)
    reports: list[LeakReport] = field(default_factory=list)

    async def revoke(self, report: LeakReport) -> OperationResult[Revocation]:
        self.reports.append(report)
        return self.results.pop(0) if self.results else OperationResult.success(data=Revocation.REVOKED)


@dataclass
class Announcer:
    results: list[OperationResult[None]] = field(default_factory=list)
    sent: list[Announcement] = field(default_factory=list)

    async def announce(self, announcement: Announcement) -> OperationResult[None]:
        self.sent.append(announcement)
        return self.results.pop(0) if self.results else OperationResult.success()


class Translator:
    def translate(self, key: str, language: str, /, **variables: str) -> str:
        return " ".join([f"{key}:{language}", *variables.values()])


class Languages:
    def shared_languages(self, *, system: WorkplaceSystem, tenant: str, conversation_id: str) -> tuple[str, ...]:
        return ("en-US", "fr-FR")

    def reply_languages(self, user_locale: str | None) -> tuple[str, ...]:
        return ("en-US",)
