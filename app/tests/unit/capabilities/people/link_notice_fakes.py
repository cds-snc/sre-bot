"""Fakes and a shared world for the link notice tests: a scripted Slack and the catalogues.

The world holds the in-memory records store under the people store, the people catalogues through the host translator and the configured
language policy (English, then French). Its Slack fake answers each reader from a script and records
every message it accepted, so a test reads who was told what.
"""

from datetime import UTC, datetime

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, job_caller
from capabilities.people.api import Account, Identity, IdentityProvider, Profile
from capabilities.people.domain import DeliveryFailure, EmailKeyer, LinkEvidence, LinkNoticeDraft, NoticeBy, SlackReader
from capabilities.people.service import LinkNoticePolicy, LinkNoticeReport, LinkNoticeSender, NoticeWording
from capabilities.people.store.items import people_table
from capabilities.people.store.people import RecordPeople
from infrastructure.i18n import get_translation_service
from infrastructure.records.in_memory import InMemoryRecordStore
from server.i18n.translator import CatalogueTranslator
from server.languages.policy import ConfiguredLanguagePolicy

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")
TABLE = people_table("sre_bot_people")
CALLER: AuditCaller = job_caller("people_slack_import")
TENANT = "E0001"
CONTACT = "C0CONTACT"
EVIDENCE = LinkEvidence("account-key", "identity-key")
IMPORT = LinkNoticeDraft(NoticeBy.IMPORT)
POLICY = ConfiguredLanguagePolicy(shared=("en-US", "fr-FR"), supported=("en-US", "fr-FR"))


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 18, 20, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class FakeSlack:
    """Answers ``users.info`` from ``readers`` (default: an English member) and refuses posts listed in ``refusals``."""

    def __init__(self) -> None:
        self.readers: dict[str, SlackReader | DeliveryFailure] = {}
        self.refusals: dict[str, DeliveryFailure] = {}
        self.sent: list[tuple[str, str]] = []

    async def reader(self, user_id: str) -> SlackReader | DeliveryFailure:
        return self.readers.get(user_id, SlackReader(user_id=user_id, locale="en-US"))

    async def send(self, user_id: str, text: str) -> DeliveryFailure | None:
        refusal = self.refusals.get(user_id)
        if refusal is not None:
            return refusal
        self.sent.append((user_id, text))
        return None

    def told(self) -> list[str]:
        return [user_id for user_id, _ in self.sent]


class World:
    """One test's people store, Slack fake and sender."""

    def __init__(self, *, max_per_run: int = 50) -> None:
        self.records = InMemoryRecordStore()
        self.clock = Clock()
        self.people = RecordPeople(self.records, TABLE, InMemoryAuditTrail(), max_merge_hops=5, keyer=KEYER, clock=self.clock)
        self.slack = FakeSlack()
        self.policy = LinkNoticePolicy(tenant=TENANT, contact_channel=CONTACT, max_per_run=max_per_run)

    def sender(self) -> LinkNoticeSender:
        wording = NoticeWording(CatalogueTranslator(get_translation_service()), POLICY.reply_languages, CONTACT)
        return LinkNoticeSender(self.people, self.slack, wording, self.policy, clock=self.clock)

    async def run(self) -> LinkNoticeReport:
        result = await self.sender().run()
        assert result.is_success and result.data is not None, result
        return result.data

    async def person(self, n: int = 1, name: str | None = "Alice Martin") -> str:
        identity = Identity(IdentityProvider.GOOGLE, "C0123abc", f"104857{n}")
        created = await self.people.create_person(CALLER, identity, Profile(display_name=name, email="alice@example.test"))
        assert created.data is not None
        return created.data.id

    async def link(self, person_id: str, user_id: str, draft: LinkNoticeDraft | None = IMPORT, tenant: str = TENANT) -> Account:
        account = Account.slack(tenant, user_id)
        await self.people.create_account_claim(account)
        linked = await self.people.link_sso_email(CALLER, person_id, account, EVIDENCE, notice=draft)
        assert linked.is_success, linked
        return account

    async def due(self) -> int:
        listed = await self.people.due_link_notices(100)
        assert listed.data is not None
        return len(listed.data)
