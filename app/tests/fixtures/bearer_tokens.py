"""Signing keys generated at runtime, minted bearer tokens and a key-set stub for authentication tests.

No key material is written in source: every key is generated when a test asks
for one. The key-set stub answers the issuer's public key for any token, so the
real JWT validation (issuer, audience, pinned algorithms, expiry) runs with no
network call.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt import PyJWKClient

from infrastructure.security.jwks import JWKSManager
from infrastructure.security.settings import IssuerEntry, SecuritySettings

TEST_ISSUER = "https://idp.test.invalid/api/auth"
TEST_AUDIENCE = "sre-bot-test"
BACKSTAGE_USER_TYPE = "vnd.backstage.user"
TEST_SUBJECT = "user:default/test.person"
TEST_EMAIL = "test.person@example.invalid"

type PrivateKey = ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey
type PublicKey = ec.EllipticCurvePublicKey | rsa.RSAPublicKey


def generate_ec_key() -> ec.EllipticCurvePrivateKey:
    """A fresh P-256 key, as Backstage signs its identity tokens (ES256)."""
    return ec.generate_private_key(ec.SECP256R1())


def generate_rsa_key() -> rsa.RSAPrivateKey:
    """A fresh 2048-bit RSA key for RS256 tokens."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def mint(
    private_key: PrivateKey | bytes,
    *,
    algorithm: str = "ES256",
    typ: str | None = BACKSTAGE_USER_TYPE,
    claims: dict[str, Any] | None = None,
    drop: tuple[str, ...] = (),
) -> str:
    """A signed token shaped like a Backstage user identity token, with claims overridden or dropped.

    The claims are signed as given, with no PyJWT claim validation, so malformed claims can be minted.
    """
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "iss": TEST_ISSUER,
        "aud": TEST_AUDIENCE,
        "sub": TEST_SUBJECT,
        "email": TEST_EMAIL,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    payload.update(claims or {})
    for name in drop:
        payload.pop(name, None)
    headers: dict[str, Any] = {"kid": "test-key"}
    if typ is not None:
        headers["typ"] = typ
    # Signed through the JWS layer so a claim PyJWT would refuse to encode (a non-string
    # iss) can still be minted, as a hostile token would carry it.
    return jwt.api_jws.encode(json.dumps(payload).encode(), private_key, algorithm=algorithm, headers=headers)


@dataclass(frozen=True)
class _SigningKey:
    key: PublicKey


class StubKeySet:
    """Answers the issuer's public key for any token, as PyJWKClient would after fetching its key set."""

    def __init__(self, public_key: PublicKey) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, token: str) -> _SigningKey:
        return _SigningKey(self._public_key)


def issuer_settings(
    *,
    algorithms: tuple[str, ...] = ("ES256",),
    token_type: str | None = BACKSTAGE_USER_TYPE,
    **overrides: Any,
) -> SecuritySettings:
    """Security settings trusting TEST_ISSUER for TEST_AUDIENCE, with no file or environment value read."""
    entry = IssuerEntry(
        issuer=TEST_ISSUER,
        jwks_uri="https://idp.test.invalid/api/auth/.well-known/jwks.json",
        algorithms=list(algorithms),
        audience=TEST_AUDIENCE,
        token_type=token_type,
    )
    return SecuritySettings(_env_file=None, issuers=[entry], **overrides)


def stubbed_jwks_manager(settings: SecuritySettings, public_key: PublicKey) -> JWKSManager:
    """A JWKS manager over the settings' issuers whose key-set client for TEST_ISSUER is the stub."""
    manager = JWKSManager(issuer_config=settings.issuer_config)
    manager.jwks_clients[TEST_ISSUER] = cast(PyJWKClient, StubKeySet(public_key))
    return manager
