"""Items of the people table: their attribute names, the table declaration and the readers that map items to records."""

from datetime import datetime
from typing import Any
from urllib.parse import unquote

from capabilities.people.api import (
    Account,
    Identity,
    IdentityProvider,
    Person,
    PersonStatus,
    Platform,
    Profile,
    Provenance,
)
from capabilities.people.domain import (
    AccountState,
    Delivery,
    FlagReason,
    IdentityState,
    LinkEvidence,
    LinkNotice,
    NoticeBy,
    NoticeKind,
    SlackMembership,
)
from capabilities.people.store.keys import (
    PARTITION,
    SORT,
)
from contracts.records import (
    KeySchema,
    RecordIndex,
    RecordTable,
    RemoveAttribute,
    SetAttribute,
)

PERSON_ID = "person_id"
MERGED_INTO = "merged_into"
REMOVED_AT = "removed_at"
STATUS = "status"
INACTIVE_SINCE = "inactive_since"
MANAGER_ID = "manager_id"
# On an identity claim: whether its IdP still has it active (absent counts as active), since when it is
# not, and the fingerprint of the profile an import last read from it.
IDP_ACTIVE = "idp_active"
IDP_INACTIVE_SINCE = "idp_inactive_since"
PROFILE_FINGERPRINT = "profile_fingerprint"
# On an identity claim: the keyed hash of the identity's email (EmailKey), which an sso_email match reads.
EMAIL_KEY = "email_key"
# On an account claim: the platform's attributes as an import last read them, whether the platform
# still has the account active (absent counts as active) and since when not, and, once linked by
# sso_email, the link's provenance, its evidence and any open flag (mirrored on the link).
PLATFORM_ACTIVE = "platform_active"
PLATFORM_INACTIVE_SINCE = "platform_inactive_since"
MEMBERSHIP = "membership"
LINK_PROVENANCE = "provenance"
EVIDENCE_ACCOUNT_KEY = "evidence_account_key"
EVIDENCE_IDENTITY_KEY = "evidence_identity_key"
FLAG_REASON = "flag_reason"
FLAGGED_AT = "flagged_at"
# One item per flagged link, so SRE lists flags with one query: pk FLAG_PARTITION, sk the link's sort key.
FLAG_PARTITION = "flag#link"
# One item per due link notice, so the notice job lists them with one query: pk NOTICE_PARTITION, sk
# the event's time, the account's link sort key and a random part, so the oldest is read first and two
# changes at the same instant are two notices. The item is the due
# state: closing the notice deletes it. It holds ids only (decisions/people-and-accounts.md, Link notice).
NOTICE_PARTITION = "notice#link"
NOTICE_KIND = "kind"
NOTICE_AT = "at"
NOTICE_BY = "by"
NOTICE_ADMIN = "admin_id"
NOTICE_REASON = "reason"
NOTICE_PLATFORM = "platform"
NOTICE_TENANT = "tenant"
NOTICE_ACCOUNT = "account_id"
# On a notice item: how telling each reader ended, by Slack user id, the version that guards it, and
# when it was closed (set just before its delete, so a closed notice is never listed again).
NOTICE_TOLD = "told"
NOTICE_VERSION = "version"
NOTICE_CLOSED_AT = "closed_at"
SEEN_AT = "seen_at"
PROFILE_ATTRIBUTES = ("display_name", "email", MANAGER_ID)
LINK_TARGET = "person_link"
PERSON_TARGET = "person"

PERSON_RECORD_UNREADABLE = "people_person_record_unreadable"
LINK_RECORD_UNREADABLE = "people_link_record_unreadable"
NOTICE_RECORD_UNREADABLE = "people_link_notice_unreadable"


BY_EMAIL_KEY = "by_email_key"


def people_table(name: str) -> RecordTable:
    """The people table: ``pk`` and ``sk`` strings, the keys-only ``by_email_key`` index and no expiry (terraform/dynamodb.tf).

    Only identity claims carry ``email_key``, so the index is sparse; it copies keys only, since the
    key is personal data, and a match is read again by its table key.
    """
    return RecordTable(
        name=name,
        key=KeySchema(partition=PARTITION, sort=SORT),
        indexes={BY_EMAIL_KEY: RecordIndex(physical_name=BY_EMAIL_KEY, key=KeySchema(partition=EMAIL_KEY), keys_only=True)},
    )


def _person_from(item: dict[str, Any]) -> Person:
    """The person an item holds; raises ``ValueError`` or ``KeyError`` when it cannot be read."""
    return Person(
        id=item[PERSON_ID],
        status=PersonStatus(item["status"]),
        primary_identity=Identity(IdentityProvider(item["primary_idp"]), item["primary_tenant"], item["primary_subject"]),
        profile=Profile(display_name=item.get("display_name"), email=item.get("email"), manager_id=item.get(MANAGER_ID)),
        created_at=datetime.fromisoformat(item["created_at"]),
        merged_into=item.get(MERGED_INTO),
        inactive_since=datetime.fromisoformat(item[INACTIVE_SINCE]) if item.get(INACTIVE_SINCE) else None,
    )


def _profile_values(profile: Profile) -> dict[str, str]:
    """The profile's stored attributes; an empty one is left out."""
    return {
        name: value
        for name, value in zip(PROFILE_ATTRIBUTES, (profile.display_name, profile.email, profile.manager_id), strict=True)
        if value
    }


def _state_from(idp: IdentityProvider, tenant: str, item: dict[str, Any]) -> IdentityState:
    """The identity state a claim item holds; raises ``ValueError`` on an empty subject."""
    holder = item.get(PERSON_ID)
    fingerprint = item.get(PROFILE_FINGERPRINT)
    email_key = item.get(EMAIL_KEY)
    return IdentityState(
        identity=Identity(idp, tenant, unquote(str(item.get(SORT, "")))),
        person_id=holder if isinstance(holder, str) else None,
        active=item.get(IDP_ACTIVE) is not False,
        fingerprint=fingerprint if isinstance(fingerprint, str) else None,
        email_key=email_key if isinstance(email_key, str) else None,
    )


def _text(item: dict[str, Any], name: str) -> str | None:
    value = item.get(name)
    return value if isinstance(value, str) and value else None


def _account_state_from(platform: Platform, tenant: str, item: dict[str, Any]) -> AccountState:
    """The account state a claim item holds; raises ``ValueError`` on an empty account id."""
    account_id = unquote(str(item.get(SORT, "")))
    if not account_id:
        raise ValueError("an account claim names its account")
    membership, provenance, flag = _text(item, MEMBERSHIP), _text(item, LINK_PROVENANCE), _text(item, FLAG_REASON)
    account_key, identity_key = _text(item, EVIDENCE_ACCOUNT_KEY), _text(item, EVIDENCE_IDENTITY_KEY)
    return AccountState(
        account=Account(platform.value, tenant, account_id),
        person_id=_text(item, PERSON_ID),
        active=item.get(PLATFORM_ACTIVE) is not False,
        display_name=_text(item, "display_name"),
        email=_text(item, "email"),
        membership=SlackMembership(membership) if membership is not None and membership in SlackMembership else None,
        provenance=Provenance(provenance) if provenance is not None and provenance in Provenance else None,
        evidence=LinkEvidence(account_key, identity_key) if account_key and identity_key else None,
        flag_reason=FlagReason(flag) if flag is not None and flag in FlagReason else None,
        seen_at=_text(item, SEEN_AT),
    )


def _optional(name: str, value: str | None) -> SetAttribute | RemoveAttribute:
    return SetAttribute(name, value) if value else RemoveAttribute(name)


def _notice_from(item: dict[str, Any]) -> LinkNotice:
    """The link notice an item holds; raises ``KeyError`` or ``ValueError`` when it cannot be read."""
    at = datetime.fromisoformat(item[NOTICE_AT])
    if at.tzinfo is None:
        raise ValueError("a notice's time is timezone-aware")
    return LinkNotice(
        key=str(item[SORT]),
        kind=NoticeKind(item[NOTICE_KIND]),
        person_id=item[PERSON_ID],
        account=Account(Platform(item[NOTICE_PLATFORM]).value, item[NOTICE_TENANT], item[NOTICE_ACCOUNT]),
        at=at,
        by=NoticeBy(item[NOTICE_BY]),
        admin_id=_text(item, NOTICE_ADMIN),
        reason=_text(item, NOTICE_REASON),
        told={str(user_id): Delivery(outcome) for user_id, outcome in (item.get(NOTICE_TOLD) or {}).items()},
        version=int(item.get(NOTICE_VERSION) or 0),
    )
