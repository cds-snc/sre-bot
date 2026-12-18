"""The people capability's domain: a person, the identities and accounts linked to it, and how each link was made.

A person has an opaque, app-generated id; identities come from an identity provider (IdP), keyed by
provider, tenant and subject, and accounts from a chat or developer platform, keyed by platform,
tenant and account id. Emails and names are profile attributes, never keys, and the person carries
no kind, role or permission (decisions/people-and-accounts.md).
"""

import hashlib
import hmac
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum


class IdentityProvider(StrEnum):
    """An identity provider the app can trust: the Directory user id for google, the object id with its tenant for entra."""

    GOOGLE = "google"
    ENTRA = "entra"


class Platform(StrEnum):
    """A platform whose accounts can be linked to a person."""

    SLACK = "slack"
    TEAMS = "teams"
    BACKSTAGE = "backstage"


class Provenance(StrEnum):
    """How a link was made: by the IdP import, an IdP subject the platform delivered, the SSO email rule, SRE, or a proved join."""

    IDP = "idp"
    IDP_SUBJECT = "idp_subject"
    SSO_EMAIL = "sso_email"
    ADMIN = "admin"
    VERIFIED = "verified"


class PersonStatus(StrEnum):
    """Whether the person's identity is still enabled at its IdP."""

    ACTIVE = "active"
    INACTIVE = "inactive"


def new_person_id() -> str:
    """A new random person id: a canonical UUID that reveals nothing about when it was made (RFC 9562 section 8)."""
    return str(uuid.uuid4())


def is_person_id(value: str) -> bool:
    """Whether ``value`` is a person id in canonical form (lowercase, hyphenated UUID)."""
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class Identity:
    """A person's account in an identity provider, keyed by provider, tenant and subject; never an email or OIDC ``sub``."""

    idp: IdentityProvider
    tenant: str
    subject: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "idp", IdentityProvider(self.idp))
        if not self.tenant or not self.subject:
            raise ValueError("an identity needs a tenant and a subject")


@dataclass(frozen=True)
class Account:
    """A person's account on one platform, in one tenant when the platform has tenants."""

    platform: str
    tenant: str | None
    account_id: str

    @classmethod
    def slack(cls, tenant: str, user_id: str) -> Account:
        """A Slack account: the configured tenant (the Enterprise org when configured, else the workspace) and the user id."""
        return cls(Platform.SLACK.value, tenant, user_id)


type LinkTarget = Identity | Account


@dataclass(frozen=True, slots=True)
class Profile:
    """Attributes refreshed from the person's primary identity, for display and lookup only; the manager by person id."""

    display_name: str | None = None
    email: str | None = None
    manager_id: str | None = None

    def __post_init__(self) -> None:
        if self.manager_id is not None and not is_person_id(self.manager_id):
            raise ValueError("a manager is named by a person id")


@dataclass(frozen=True, slots=True)
class Person:
    """A human the app knows, by its own id; ``merged_into`` makes it a tombstone that resolves to the survivor.

    ``inactive_since`` is when the person went inactive: no identity of theirs is still active at its IdP.
    """

    id: str
    status: PersonStatus
    primary_identity: Identity
    profile: Profile
    created_at: datetime
    merged_into: str | None = None
    inactive_since: datetime | None = None

    def __post_init__(self) -> None:
        if not is_person_id(self.id):
            raise ValueError("a person id is a canonical UUID")
        object.__setattr__(self, "status", PersonStatus(self.status))
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.inactive_since is not None and self.inactive_since.tzinfo is None:
            raise ValueError("inactive_since must be timezone-aware")
        if self.merged_into is not None and (not is_person_id(self.merged_into) or self.merged_into == self.id):
            raise ValueError("merged_into names another person's id")


class FlagReason(StrEnum):
    """Why an import flagged an sso_email link for SRE: its basis no longer holds (decisions/people-and-accounts.md)."""

    EVIDENCE_DIVERGED = "evidence_diverged"
    AMBIGUOUS = "ambiguous"
    INELIGIBLE = "ineligible"
    SOURCE_REMOVED = "source_removed"


@dataclass(frozen=True, slots=True)
class Link:
    """A current link from a person to an identity or an account, with how and when it was made.

    ``flag_reason`` is set while an import has the link flagged for SRE; the link still resolves.
    """

    target: LinkTarget
    provenance: Provenance
    linked_at: datetime
    flag_reason: FlagReason | None = None


class NoticeKind(StrEnum):
    """What a link notice tells the person: an account linked to them, or unlinked from them."""

    LINKED = "linked"
    UNLINKED = "unlinked"


class NoticeBy(StrEnum):
    """Who made the change a link notice tells: the directory import, a Backstage sign-in, or SRE."""

    IMPORT = "import"
    BACKSTAGE = "backstage"
    SRE = "sre"


class Delivery(StrEnum):
    """How sending a link notice to one reader ended.

    ``GONE`` closes it for that reader (Slack says the reader cannot receive it); ``RETRY`` keeps it due;
    ``RATE_LIMITED`` and ``OPERATOR_FAULT`` (a fault of the bot's own token) also stop the run.
    """

    SENT = "sent"
    GONE = "gone"
    RETRY = "retry"
    RATE_LIMITED = "rate_limited"
    OPERATOR_FAULT = "operator_fault"


@dataclass(frozen=True, slots=True)
class LinkNoticeDraft:
    """What the writer of a link change adds for its notice: who made it and, for SRE, the admin's Slack id and reason."""

    by: NoticeBy
    admin_id: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "by", NoticeBy(self.by))
        if self.by is NoticeBy.SRE and not self.admin_id:
            raise ValueError("an SRE link notice names its admin")


@dataclass(frozen=True, slots=True)
class LinkNotice:
    """A due link notice (NIST SP 800-63C-4 3.8): an account linked to or unlinked from a person, when and by whom.

    ``key`` is the notice's own key in the store; it holds ids only, never an email. ``told`` records,
    by Slack user id, how telling each reader already ended, so no later run tells them again;
    ``version`` guards that record against an overlapping run.
    """

    key: str
    kind: NoticeKind
    person_id: str
    account: Account
    at: datetime
    by: NoticeBy
    admin_id: str | None = None
    reason: str | None = None
    told: Mapping[str, Delivery] = field(default_factory=dict)
    version: int = 0


@dataclass(frozen=True, slots=True)
class SlackReader:
    """A Slack user a link notice is sent to, as ``users.info`` reads them: their locale, and whether Slack still has them."""

    user_id: str
    locale: str | None
    deleted: bool = False
    bot: bool = False


@dataclass(frozen=True, slots=True)
class DeliveryFailure:
    """A reader Slack would not read or message, with the Slack code that said so."""

    outcome: Delivery
    code: str


@dataclass(frozen=True, slots=True)
class IdentityState:
    """An identity's claim as an IdP import reads it: the person holding it, whether the IdP still has it active, and
    the fingerprint of the profile last imported from it."""

    identity: Identity
    person_id: str | None
    active: bool
    fingerprint: str | None
    email_key: str | None = None


EMAIL_KEY_VERSION = "v2"
EMAIL_KEY_SECRET_MIN_LENGTH = 32


@dataclass(frozen=True, slots=True)
class EmailKey:
    """The lookup value of an email, as an ``EmailKeyer`` derives it; compared, stored and indexed, never logged."""

    value: str


@dataclass(frozen=True, slots=True)
class EmailKeyer:
    """Derives an email's key: a versioned HMAC-SHA-256, under a secret kept apart from the records, of the address
    trimmed and lowercased in ASCII.

    Keyed so that a list of addresses cannot be hashed and matched against the stored keys without the
    secret (NIST SP 800-63C-4 3.4.1.1; EDPB Guidelines 01/2025 on pseudonymisation). The key is still
    personal data like the address: never logged or audited, and scrubbed with it. Only an ASCII
    address has one, so a Unicode case mapping can never make two addresses match
    (decisions/people-and-accounts.md).
    """

    secret: bytes = field(repr=False)

    @classmethod
    def from_secret(cls, secret: str) -> EmailKeyer:
        """A keyer over ``secret``; ``ValueError`` when it is shorter than 32 characters."""
        if len(secret) < EMAIL_KEY_SECRET_MIN_LENGTH:
            raise ValueError(f"an email key secret needs at least {EMAIL_KEY_SECRET_MIN_LENGTH} characters")
        return cls(secret.encode())

    def of(self, email: str | None) -> EmailKey | None:
        """The key of ``email``; ``None`` when it is empty, not an address, or not ASCII before case folding."""
        stripped = (email or "").strip()
        if not stripped or "@" not in stripped or not stripped.isascii():
            return None
        normalized = stripped.lower()
        digest = hmac.new(self.secret, normalized.encode(), hashlib.sha256).hexdigest()
        return EmailKey(f"{EMAIL_KEY_VERSION}:{digest}")


class SlackMembership(StrEnum):
    """What a Slack user is in its workspace: a full member, a guest, or invited and not yet signed in."""

    MEMBER = "member"
    GUEST = "guest"
    INVITED = "invited"


@dataclass(frozen=True, slots=True)
class SlackMember:
    """A Slack user as the workspace listing reads it; ``user_id`` is the Enterprise-wide id when Slack gives one.

    ``bot`` covers bots, workflow bots, bot profiles and Slackbot; ``stranger`` a user of another
    organisation (Slack Connect).
    """

    user_id: str
    team_id: str | None
    enterprise_id: str | None = None
    display_name: str | None = None
    email: str | None = None
    deleted: bool = False
    bot: bool = False
    guest: bool = False
    invited: bool = False
    stranger: bool = False
    email_confirmed: bool = True

    @property
    def membership(self) -> SlackMembership:
        """Guest before invited: a guest invitee is a guest."""
        if self.guest:
            return SlackMembership.GUEST
        if self.invited:
            return SlackMembership.INVITED
        return SlackMembership.MEMBER


@dataclass(frozen=True, slots=True)
class LinkEvidence:
    """What an sso_email link was made on: the account's email key and the linked identity's, as they then were."""

    account_key: str
    identity_key: str


@dataclass(frozen=True, slots=True)
class AccountState:
    """An account's claim as an import reads it: its holder, platform state and attributes, and its link's basis.

    ``seen_at`` is when an import last wrote the claim; the next update is guarded on it, so a run
    writing from a stale read conflicts instead of overwriting a newer one.
    """

    account: Account
    person_id: str | None
    active: bool
    display_name: str | None
    email: str | None
    membership: SlackMembership | None
    provenance: Provenance | None = None
    evidence: LinkEvidence | None = None
    flag_reason: FlagReason | None = None
    seen_at: str | None = None


@dataclass(frozen=True, slots=True)
class SsoEmailSource:
    """A platform tenant SRE confirmed signs members in through SSO with emails they cannot change, dated.

    Its accounts may link by sso_email to identities of ``idp`` in ``idp_tenant`` whose email is in
    ``allowed_domains``, while the confirmation is younger than the re-confirmation period.
    """

    platform: Platform
    tenant: str
    idp: IdentityProvider
    idp_tenant: str
    allowed_domains: frozenset[str]
    confirmed_on: date

    def confirmed(self, today: date, reconfirm_days: int) -> bool:
        """Whether the confirmation still holds on ``today``."""
        return today - self.confirmed_on <= timedelta(days=reconfirm_days)

    def allows(self, email: str) -> bool:
        """Whether the address is in one of the allowed domains."""
        return email.strip().lower().rpartition("@")[2] in self.allowed_domains


class Verdict(StrEnum):
    """The sso_email rule's answer for one account."""

    LINK = "link"
    INELIGIBLE = "ineligible"
    NO_SOURCE = "no_source"
    SOURCE_UNCONFIRMED = "source_unconfirmed"
    NON_ASCII = "non_ascii"
    DOMAIN_REFUSED = "domain_refused"
    NO_MATCH = "no_match"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class Decision:
    """A verdict; for ``LINK``, the one identity matched and the evidence to record."""

    verdict: Verdict
    identity: IdentityState | None = None
    evidence: LinkEvidence | None = None


def decide_sso_email(
    email: str | None,
    *,
    eligible: bool,
    source: SsoEmailSource | None,
    active_by_key: Mapping[str, Sequence[IdentityState]],
    today: date,
    reconfirm_days: int,
    keyer: EmailKeyer,
) -> Decision:
    """Whether an account links by sso_email: eligible, in a confirmed source, ASCII, allowed, exactly one active match.

    ``active_by_key`` holds the active, held identities of the source's IdP tenant by email key.
    """
    if not eligible or not email:
        return Decision(Verdict.INELIGIBLE)
    if source is None:
        return Decision(Verdict.NO_SOURCE)
    if not source.confirmed(today, reconfirm_days):
        return Decision(Verdict.SOURCE_UNCONFIRMED)
    key = keyer.of(email)
    if key is None:
        return Decision(Verdict.NON_ASCII)
    if not source.allows(email):
        return Decision(Verdict.DOMAIN_REFUSED)
    matches = active_by_key.get(key.value, ())
    if not matches:
        return Decision(Verdict.NO_MATCH)
    if len(matches) > 1:
        return Decision(Verdict.AMBIGUOUS)
    (identity,) = matches
    return Decision(Verdict.LINK, identity, LinkEvidence(account_key=key.value, identity_key=identity.email_key or key.value))


class Recheck(StrEnum):
    """What a re-check does to an sso_email link: nothing, flag it, keep its open flag, or clear its flag."""

    KEEP = "keep"
    FLAG = "flag"
    OPEN = "open"
    UNFLAG = "unflag"


def recheck_sso_email(
    evidence: LinkEvidence | None,
    flag: FlagReason | None,
    *,
    current: LinkEvidence | None,
    active_matches: int,
    eligible: bool,
    source_present: bool,
) -> tuple[Recheck, FlagReason | None]:
    """Re-check an sso_email link against the current listing; never moves it to another person.

    ``current`` is the account's and the linked identity's email keys now (``None`` when either has
    none) and ``active_matches`` how many active identities hold the account's key. A lapsed source
    confirmation flags nothing; a linked identity going inactive flags nothing (offboarding).
    """
    reason: FlagReason | None = None
    if not source_present:
        reason = FlagReason.SOURCE_REMOVED
    elif not eligible:
        reason = FlagReason.INELIGIBLE
    elif current is None or current != evidence:
        reason = FlagReason.EVIDENCE_DIVERGED
    elif active_matches > 1:
        reason = FlagReason.AMBIGUOUS
    if reason is None:
        return (Recheck.UNFLAG, None) if flag is not None else (Recheck.KEEP, None)
    return (Recheck.OPEN, reason) if flag is not None else (Recheck.FLAG, reason)
