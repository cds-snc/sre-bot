"""GitHub vendor settings slice: the [github] table of the configuration files.

Exposes ``GitHubSettings``, its tenant entry ``GitHubTenant``, and the cached
``get_github_settings()`` provider, read at use by ``build_github_client``.

The app acts as one GitHub App installed on each organisation it manages, so the tenant entry
names the app and the organisations; none is a secret. Each organisation's installation id is
looked up by the client at first use, so installing the app on an organisation and listing its
login is the whole setup. The app's private key is the only secret and comes from the
environment. The slice is validated at boot with no network call; whether a consumer requires
GitHub is the consumer's, not this slice's.
"""

import re
from functools import lru_cache
from urllib.parse import urlsplit

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice, env_only

# A GitHub login: alphanumerics and single inner hyphens, at most 39 characters. Checked at boot
# so a configured organisation is always safe in an API path.
_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")


class GitHubTenant(BaseModel):
    """The GitHub App this instance acts as and the organisations it is installed on."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    app_id: int = Field(gt=0, description="The GitHub App's id, the issuer of its JWT.")
    organizations: tuple[str, ...] = Field(
        min_length=1,
        description="Logins of the organisations the app is installed on and acts in; each installation is looked up at first use.",
    )
    api_url: str = Field(default="https://api.github.com", description="Base URL of the GitHub REST API: https.")

    @field_validator("organizations")
    @classmethod
    def _logins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        invalid = [login for login in value if not _LOGIN.fullmatch(login)]
        if invalid:
            raise ValueError(f"organizations holds an invalid GitHub login: {', '.join(invalid)}")
        if len({login.casefold() for login in value}) != len(value):
            raise ValueError("organizations lists an organisation twice (logins are case-insensitive)")
        return value

    @field_validator("api_url")
    @classmethod
    def _https(cls, value: str) -> str:
        # Request paths are appended to the base URL as text, so it carries no query, fragment or credentials.
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and "?" not in value and "#" not in value and "@" not in parts.netloc:
            return value.rstrip("/")
        raise ValueError("api_url must be an https URL with no credentials, query or fragment")

    def organization(self, login: str) -> str | None:
        """Return the configured login matching ``login`` case-insensitively, or ``None`` when not listed."""
        return next((org for org in self.organizations if org.casefold() == login.casefold()), None)


class GitHubSettings(ConfigurationSlice):
    """Vendor credential, endpoint and timeout settings for the GitHub REST API.

    Keys of [github]:
        timeout_seconds: the per-attempt timeout.
        connect_retries: retries of a connection that never opened, set once on the transport.
        [github.tenant] app_id, organizations, api_url: the app and the organisations it is
        installed on. Default: none (GitHub not configured).

    Environment only:
        GITHUB__PRIVATE_KEY: the app's PEM RSA private key, loaded at boot; ``\\n`` escapes are
        accepted for newlines.
        A tenant entry needs the key and the key needs a tenant entry, so GitHub is never half
        configured. GitHub refuses Codespaces and Actions secret names starting ``GITHUB_``, so a
        developer's key comes from their own app/.env.
    """

    model_config = SettingsConfigDict(toml_table_header=("github",), env_prefix="GITHUB__")

    tenant: GitHubTenant | None = Field(default=None, description="The GitHub App and the organisations it acts in.")
    private_key: SecretStr = env_only("GitHub App private key (PEM) that signs the app JWT.", "local", default=SecretStr(""))
    timeout_seconds: float = Field(default=30.0, gt=0, description="Per-attempt HTTP timeout in seconds.")
    connect_retries: int = Field(
        default=2,
        ge=0,
        description="Retries of a connection that never opened (connect error or timeout); a sent request is never repeated.",
    )

    @model_validator(mode="after")
    def _tenant_and_key_go_together(self) -> GitHubSettings:
        key = self.private_key.get_secret_value()
        if self.tenant is not None and not key:
            raise ValueError("GITHUB__PRIVATE_KEY is required when [github.tenant] is set")
        if self.tenant is None and key:
            raise ValueError("GITHUB__PRIVATE_KEY is set but [github.tenant] is not")
        if key and not _is_rsa_private_key(self.private_key_pem()):
            raise ValueError("GITHUB__PRIVATE_KEY must be a PEM-encoded RSA private key")
        return self

    def private_key_pem(self) -> str:
        """Return the app's private key as PEM text, with ``\\n`` escapes turned into newlines."""
        return self.private_key.get_secret_value().replace("\\n", "\n")


def _is_rsa_private_key(pem: str) -> bool:
    """Load the key with no network call; the outcome is a bool so no parser error can carry key material."""
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    except ValueError, TypeError, UnsupportedAlgorithm:
        return False
    return isinstance(key, rsa.RSAPrivateKey)


@lru_cache(maxsize=1)
def get_github_settings() -> GitHubSettings:
    """Return the process-wide ``GitHubSettings`` singleton."""
    return GitHubSettings()
