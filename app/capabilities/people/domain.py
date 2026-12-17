"""The people capability's domain: a person, the identities and accounts linked to it, and how each link was made.

A person has an opaque, app-generated id; identities come from an identity provider (IdP), keyed by
provider, tenant and subject, and accounts from a chat or developer platform, keyed by platform,
tenant and account id. Emails and names are profile attributes, never keys, and the person carries
no kind, role or permission (decisions/people-and-accounts.md).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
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


@dataclass(frozen=True, slots=True)
class Link:
    """A current link from a person to an identity or an account, with how and when it was made."""

    target: LinkTarget
    provenance: Provenance
    linked_at: datetime


@dataclass(frozen=True, slots=True)
class IdentityState:
    """An identity's claim as an IdP import reads it: the person holding it, whether the IdP still has it active, and
    the fingerprint of the profile last imported from it."""

    identity: Identity
    person_id: str | None
    active: bool
    fingerprint: str | None
