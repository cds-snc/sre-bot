"""The host Authenticator resolves a bearer token to an actor reference over the real JWT validation.

Keys are generated at runtime and a stub key-set client answers the issuer's
public key, so issuer, audience, pinned algorithms, expiry and the token type
are checked by the real code with no network call. Security settings are built
with explicit values and no file or environment read. Every refusal must be
UNAUTHORIZED with TOKEN_REFUSED, and no log line may carry the token.
"""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from structlog.testing import capture_logs

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference, Authenticator
from server.security.authenticator import DEV_BYPASS_ISSUER, JwtAuthenticator
from tests.fixtures.bearer_tokens import (
    TEST_EMAIL,
    TEST_ISSUER,
    TEST_SUBJECT,
    generate_ec_key,
    generate_rsa_key,
    issuer_settings,
    mint,
    stubbed_jwks_manager,
)

pytestmark = pytest.mark.unit

_KEY = generate_ec_key()


def _authenticator(*, environment: str = "local", **settings_overrides: Any) -> JwtAuthenticator:
    settings = issuer_settings(**settings_overrides)
    return JwtAuthenticator(stubbed_jwks_manager(settings, _KEY.public_key()), settings, environment)


def _assert_refused(result: OperationResult[ActorReference]) -> None:
    assert result.status is OperationStatus.UNAUTHORIZED
    assert result.error_code == ErrorCode.TOKEN_REFUSED
    assert result.data is None


def test_the_host_implementation_satisfies_the_contract() -> None:
    authenticator: Authenticator = _authenticator()

    assert isinstance(authenticator, JwtAuthenticator)


async def test_a_backstage_user_token_resolves_to_a_user_actor() -> None:
    result = await _authenticator().authenticate(mint(_KEY))

    assert result.is_success
    assert result.data == ActorReference(ActorKind.USER, TEST_ISSUER, TEST_SUBJECT)
    assert result.data is not None and result.data.display_email == TEST_EMAIL


async def test_a_token_without_an_email_claim_resolves_with_no_display_email() -> None:
    result = await _authenticator().authenticate(mint(_KEY, drop=("email",)))

    assert result.is_success
    assert result.data is not None and result.data.display_email is None


@pytest.mark.parametrize(("claim", "expected"), [(True, True), (False, False), ("false", None)])
async def test_the_email_verified_claim_is_carried_only_as_a_boolean(claim: object, expected: bool | None) -> None:
    """The claim is kept as the issuer said it, and anything but a JSON boolean counts as absent."""
    result = await _authenticator().authenticate(mint(_KEY, claims={"email_verified": claim}))

    assert result.data is not None and result.data.email_verified is expected


async def test_a_token_without_an_email_verified_claim_carries_none() -> None:
    result = await _authenticator().authenticate(mint(_KEY))

    assert result.data is not None and result.data.email_verified is None


async def test_an_rs256_issuer_is_verified_with_its_pinned_algorithm() -> None:
    key = generate_rsa_key()
    settings = issuer_settings(algorithms=("RS256",))
    authenticator = JwtAuthenticator(stubbed_jwks_manager(settings, key.public_key()), settings, "local")

    result = await authenticator.authenticate(mint(key, algorithm="RS256"))

    assert result.is_success


@pytest.mark.parametrize(
    "subject", ["user:default/test.person", "user:team-a/first_last.name-2", "user:default/" + "a" * 63, "user:Default/Jane"]
)
async def test_a_full_user_entity_ref_is_a_user(subject: str) -> None:
    result = await _authenticator().authenticate(mint(_KEY, claims={"sub": subject}))

    assert result.is_success
    assert result.data is not None and result.data.subject == subject


@pytest.mark.parametrize("issuer", [["https://idp.test.invalid/api/auth"], {"a": 1}, 42])
async def test_a_token_whose_issuer_is_not_a_string_is_refused(issuer: object) -> None:
    """An unverified iss of the wrong type is refused, never raised past the contract."""
    _assert_refused(await _authenticator().authenticate(mint(_KEY, claims={"iss": issuer})))


async def test_a_token_without_a_subject_is_refused() -> None:
    _assert_refused(await _authenticator().authenticate(mint(_KEY, drop=("sub",))))


@pytest.mark.parametrize(
    "subject",
    [
        "component:default/some-service",
        "group:default/team",
        "user-123",
        "user:",
        "user:default",
        "user:default/",
        "user:/test.person",
        "user:jane",
        "user:default/test person",
        "user:default/-leading",
        "user:default/trailing.",
        "user:default/a..b",
        "user:de_fault/test.person",
        "user:default/test.person/extra",
        "user:default/" + "a" * 64,
        "user:" + "a" * 64 + "/test.person",
        "User:default/test.person",
    ],
)
async def test_a_subject_that_is_not_a_user_entity_ref_is_refused(subject: str) -> None:
    _assert_refused(await _authenticator().authenticate(mint(_KEY, claims={"sub": subject})))


@pytest.mark.parametrize("typ", ["JWT", "vnd.backstage.limited-user", None])
async def test_a_token_of_another_type_than_the_issuer_names_is_refused(typ: str | None) -> None:
    _assert_refused(await _authenticator().authenticate(mint(_KEY, typ=typ)))


async def test_an_issuer_without_a_token_type_yields_no_actor_kind_until_machine_principals_exist() -> None:
    """With no token rule a token is not known to be a Backstage user token, so its kind is unknown."""
    authenticator = _authenticator(token_type=None)

    _assert_refused(await authenticator.authenticate(mint(_KEY, typ="JWT")))


async def test_a_token_type_is_not_required_to_match_when_the_issuer_names_none() -> None:
    """Without a token rule a Backstage user token still resolves: the rule narrows, it never widens."""
    result = await _authenticator(token_type=None).authenticate(mint(_KEY))

    assert result.is_success


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://untrusted.test.invalid"},
        {"aud": "another-audience"},
        {"exp": int((datetime.now(UTC) - timedelta(minutes=1)).timestamp())},
        {"nbf": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp())},
    ],
    ids=["untrusted-issuer", "wrong-audience", "expired", "not-yet-valid"],
)
async def test_a_token_failing_the_jwt_checks_is_refused(claims: dict[str, object]) -> None:
    _assert_refused(await _authenticator().authenticate(mint(_KEY, claims=claims)))


async def test_a_token_without_expiry_is_refused() -> None:
    _assert_refused(await _authenticator().authenticate(mint(_KEY, drop=("exp",))))


async def test_a_symmetric_token_is_refused() -> None:
    _assert_refused(await _authenticator().authenticate(mint(secrets.token_bytes(32), algorithm="HS256")))


async def test_a_token_signed_by_another_key_is_refused() -> None:
    _assert_refused(await _authenticator().authenticate(mint(generate_ec_key())))


@pytest.mark.parametrize("token", ["not-a-jwt", "a.b.c", ""])
async def test_garbage_is_refused(token: str) -> None:
    _assert_refused(await _authenticator().authenticate(token))


async def test_the_dev_bypass_token_resolves_to_the_dev_actor_outside_production() -> None:
    bypass = secrets.token_urlsafe(16)
    authenticator = _authenticator(dev_bypass_enabled=True, dev_bypass_token=SecretStr(bypass))

    with capture_logs() as logs:
        result = await authenticator.authenticate(bypass)

    assert result.is_success
    assert result.data == ActorReference(ActorKind.USER, DEV_BYPASS_ISSUER, "dev@local")
    assert result.data is not None and result.data.display_email == "dev@local"
    assert [entry["log_level"] for entry in logs if entry["event"] == "dev_bypass_token_used"] == ["warning"]


@pytest.mark.parametrize(
    ("environment", "enabled"),
    [("production", True), ("local", False)],
    ids=["production", "bypass-disabled"],
)
async def test_the_dev_bypass_token_is_refused_without_both_guards(environment: str, enabled: bool) -> None:
    bypass = secrets.token_urlsafe(16)
    authenticator = _authenticator(environment=environment, dev_bypass_enabled=enabled, dev_bypass_token=SecretStr(bypass))

    _assert_refused(await authenticator.authenticate(bypass))


async def test_no_log_line_carries_the_token() -> None:
    tokens = [
        mint(_KEY),
        mint(_KEY, claims={"aud": "another-audience"}),
        mint(_KEY, typ="JWT"),
        mint(_KEY, claims={"sub": "component:default/some-service"}),
        mint(_KEY, drop=("sub",)),
        mint(generate_ec_key()),
    ]
    authenticator = _authenticator()

    with capture_logs() as logs:
        for token in tokens:
            await authenticator.authenticate(token)

    rendered = repr(logs)
    assert logs
    for token in tokens:
        assert token not in rendered
        assert token.split(".")[2] not in rendered
