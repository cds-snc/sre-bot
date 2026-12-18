"""Behaviour tests for the sso_email rules: the keyed email key, the Slack account key, the link decision and its re-check.

The rules are pure functions over domain values, so each test builds the identities an import would
have read and asserts the verdict: a link only for an eligible account of a confirmed source whose
ASCII email, in an allowed domain, matches exactly one active identity; and, for an existing link,
a flag when its evidence diverges, it turns ambiguous, the account is no longer eligible or its
source is gone, cleared when the evidence agrees again.
"""

import hashlib
import hmac
from datetime import date

import pytest

from capabilities.people.api import Account, Identity, IdentityProvider, Platform
from capabilities.people.domain import (
    EmailKeyer,
    FlagReason,
    IdentityState,
    LinkEvidence,
    Recheck,
    SsoEmailSource,
    Verdict,
    decide_sso_email,
    recheck_sso_email,
)

pytestmark = pytest.mark.unit

SECRET = "a-test-email-key-secret-of-32-chars!"
KEYER = EmailKeyer.from_secret(SECRET)
TODAY = date(2026, 12, 17)
SOURCE = SsoEmailSource(
    platform=Platform.SLACK,
    tenant="T0001",
    idp=IdentityProvider.GOOGLE,
    idp_tenant="C0123abc",
    allowed_domains=frozenset({"example.test"}),
    confirmed_on=date(2026, 12, 1),
)


def _identity(subject: str, email: str, *, active: bool = True) -> IdentityState:
    key = KEYER.of(email)
    return IdentityState(
        identity=Identity(IdentityProvider.GOOGLE, "C0123abc", subject),
        person_id="00000000-0000-4000-8000-000000000001",
        active=active,
        fingerprint=None,
        email_key=key.value if key else None,
    )


def _index(*states: IdentityState) -> dict[str, list[IdentityState]]:
    index: dict[str, list[IdentityState]] = {}
    for state in states:
        if state.active and state.email_key:
            index.setdefault(state.email_key, []).append(state)
    return index


def test_an_email_key_is_the_versioned_hmac_of_the_trimmed_lowercased_address() -> None:
    """A keyed hash, so the key cannot be recomputed from a list of addresses without the secret."""
    key = KEYER.of("  Ada.Lovelace@Example.TEST ")

    assert key is not None
    expected = hmac.new(SECRET.encode(), b"ada.lovelace@example.test", hashlib.sha256).hexdigest()
    assert key.value == "v2:" + expected
    assert KEYER.of("ada.lovelace@example.test") == key
    assert key.value != "v2:" + hashlib.sha256(b"ada.lovelace@example.test").hexdigest()


def test_another_secret_gives_another_key() -> None:
    other = EmailKeyer.from_secret("another-test-secret-of-32-chars!!")

    assert other.of("ada@example.test") != KEYER.of("ada@example.test")


@pytest.mark.parametrize("secret", ["", "short", "set-outside-terraform", "x" * 31])
def test_a_secret_shorter_than_32_characters_is_refused(secret: str) -> None:
    with pytest.raises(ValueError, match="32"):
        EmailKeyer.from_secret(secret)


def test_the_secret_never_appears_in_the_keyers_repr() -> None:
    assert SECRET not in repr(KEYER)


@pytest.mark.parametrize("email", [None, "", "   ", "no-at-sign", "jos\u00e9@example.test", "john@g\u0131thub.test"])
def test_an_empty_or_non_ascii_email_has_no_key(email: str | None) -> None:
    assert KEYER.of(email) is None


def test_a_slack_account_is_keyed_by_platform_tenant_and_user_id() -> None:
    assert Account.slack("T0001", "U123") == Account("slack", "T0001", "U123")


def test_a_full_member_whose_email_matches_one_active_identity_links_with_its_evidence() -> None:
    ada = _identity("1", "ada@example.test")

    decision = decide_sso_email(
        "Ada@example.test", eligible=True, source=SOURCE, active_by_key=_index(ada), today=TODAY, reconfirm_days=365, keyer=KEYER
    )

    assert decision.verdict is Verdict.LINK
    assert decision.identity == ada
    assert decision.evidence == LinkEvidence(account_key=ada.email_key or "", identity_key=ada.email_key or "")


@pytest.mark.parametrize(
    ("email", "eligible", "source", "states", "verdict"),
    [
        ("ada@example.test", False, SOURCE, [_identity("1", "ada@example.test")], Verdict.INELIGIBLE),
        ("ada@example.test", True, None, [_identity("1", "ada@example.test")], Verdict.NO_SOURCE),
        ("ada@other.test", True, SOURCE, [_identity("1", "ada@other.test")], Verdict.DOMAIN_REFUSED),
        ("jos\u00e9@example.test", True, SOURCE, [], Verdict.NON_ASCII),
        ("ada@example.test", True, SOURCE, [], Verdict.NO_MATCH),
        ("ada@example.test", True, SOURCE, [_identity("1", "ada@example.test", active=False)], Verdict.NO_MATCH),
        (
            "ada@example.test",
            True,
            SOURCE,
            [_identity("1", "ada@example.test"), _identity("2", "ADA@example.test")],
            Verdict.AMBIGUOUS,
        ),
        (None, True, SOURCE, [], Verdict.INELIGIBLE),
    ],
)
def test_no_link_is_made_unless_every_condition_holds(
    email: str | None, eligible: bool, source: SsoEmailSource | None, states: list[IdentityState], verdict: Verdict
) -> None:
    decision = decide_sso_email(
        email, eligible=eligible, source=source, active_by_key=_index(*states), today=TODAY, reconfirm_days=365, keyer=KEYER
    )

    assert decision.verdict is verdict
    assert decision.identity is None


def test_a_source_past_its_reconfirmation_period_makes_no_link() -> None:
    ada = _identity("1", "ada@example.test")

    decision = decide_sso_email(
        "ada@example.test",
        eligible=True,
        source=SOURCE,
        active_by_key=_index(ada),
        today=date(2027, 12, 2),
        reconfirm_days=365,
        keyer=KEYER,
    )

    assert decision.verdict is Verdict.SOURCE_UNCONFIRMED
    assert SOURCE.confirmed(date(2027, 12, 1), 365)
    assert not SOURCE.confirmed(date(2027, 12, 2), 365)


EVIDENCE = LinkEvidence(account_key="v1:a", identity_key="v1:a")


@pytest.mark.parametrize(
    ("current", "matches", "eligible", "source_present", "reason"),
    [
        (LinkEvidence("v1:b", "v1:a"), 1, True, True, FlagReason.EVIDENCE_DIVERGED),
        (LinkEvidence("v1:a", "v1:b"), 1, True, True, FlagReason.EVIDENCE_DIVERGED),
        (None, 1, True, True, FlagReason.EVIDENCE_DIVERGED),
        (EVIDENCE, 2, True, True, FlagReason.AMBIGUOUS),
        (EVIDENCE, 1, False, True, FlagReason.INELIGIBLE),
        (EVIDENCE, 1, True, False, FlagReason.SOURCE_REMOVED),
    ],
)
def test_a_link_whose_basis_is_gone_is_flagged_once_and_stays_open(
    current: LinkEvidence | None, matches: int, eligible: bool, source_present: bool, reason: FlagReason
) -> None:
    first = recheck_sso_email(
        EVIDENCE, None, current=current, active_matches=matches, eligible=eligible, source_present=source_present
    )
    again = recheck_sso_email(
        EVIDENCE, reason, current=current, active_matches=matches, eligible=eligible, source_present=source_present
    )

    assert first == (Recheck.FLAG, reason)
    assert again == (Recheck.OPEN, reason)


def test_a_flag_clears_when_the_evidence_agrees_again_and_a_sound_link_is_kept() -> None:
    cleared = recheck_sso_email(
        EVIDENCE, FlagReason.EVIDENCE_DIVERGED, current=EVIDENCE, active_matches=1, eligible=True, source_present=True
    )
    kept = recheck_sso_email(EVIDENCE, None, current=EVIDENCE, active_matches=1, eligible=True, source_present=True)
    identity_gone_inactive = recheck_sso_email(
        EVIDENCE, None, current=EVIDENCE, active_matches=0, eligible=True, source_present=True
    )

    assert cleared == (Recheck.UNFLAG, None)
    assert kept == (Recheck.KEEP, None)
    assert identity_gone_inactive == (Recheck.KEEP, None)


def test_an_address_with_a_unicode_letter_that_lowercases_to_ascii_has_no_key() -> None:
    assert KEYER.of("\u212aate@example.test") is None
    assert KEYER.of("kate@example.test") is not None
