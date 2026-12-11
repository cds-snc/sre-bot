"""Rate-limiter store settings: the [rate_limit_store] table of the configuration files."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice, SettingError

IN_PROCESS_SCHEME = "async+memory"
SINGLE_NODE_SCHEMES = frozenset({"async+valkey", "async+valkeys"})
CLUSTER_SCHEME = "async+valkey+cluster"
NETWORK_SCHEMES = SINGLE_NODE_SCHEMES | {CLUSTER_SCHEME}
# A network store without authentication is accepted only where nothing else can reach it.
UNAUTHENTICATED_ENVIRONMENTS = frozenset({"local", "ci"})


def uri_scheme(uri: str) -> str:
    """Return the scheme of a store URI, without the ``://``."""
    return uri.partition("://")[0]


class RateLimitStoreSettings(ConfigurationSlice):
    """Where the shared rate-limit counters live and how the limiter connects.

    Keys of [rate_limit_store]:
        uri: async+memory:// (one process), async+valkey[s]://host:port or
            async+valkey+cluster://host:port. Default: async+memory://.
        tls: connect over TLS; a single-node URI says it by its scheme. Default: false.
        identity: "none" or "aws_iam" (IAM tokens for user_id on the cache_name serverless cache).
        user_id, cache_name: the ElastiCache user and serverless cache for aws_iam.
        timeout_seconds: most one acquisition waits on the store before failing open. Default: 0.25.
        probe_timeout_seconds: most the boot probe waits, connection included. Default: 5.
        key_prefix: prefix of every counter key; the store user's ACL admits only it. Default: sre-bot-rl.
        unavailable_report_interval_seconds: one ERROR per interval per instance while the store fails. Default: 60.
    """

    model_config = SettingsConfigDict(toml_table_header=("rate_limit_store",), env_prefix="RATE_LIMIT_STORE__")

    uri: str = Field(default="async+memory://", description="Store URI; its scheme selects the limiter.")
    tls: bool = Field(default=False, description="Connect to the store over TLS.")
    identity: Literal["none", "aws_iam"] = Field(default="none", description="How the limiter proves its identity to the store.")
    user_id: str = Field(default="", description="ElastiCache user the IAM tokens are signed for.")
    cache_name: str = Field(default="", description="ElastiCache serverless cache the IAM tokens are signed for.")
    timeout_seconds: float = Field(default=0.25, gt=0, le=5, description="Most one acquisition waits on the store.")
    probe_timeout_seconds: float = Field(default=5.0, gt=0, le=30, description="Most the boot probe waits on the store.")
    key_prefix: str = Field(default="sre-bot-rl", min_length=1, description="Prefix of every counter key.")
    unavailable_report_interval_seconds: int = Field(
        default=60, ge=1, le=3600, description="Seconds between two store-unavailable ERROR events of one instance."
    )

    @model_validator(mode="after")
    def _consistent(self) -> RateLimitStoreSettings:
        scheme = uri_scheme(self.uri)
        if scheme != IN_PROCESS_SCHEME and scheme not in NETWORK_SCHEMES:
            raise ValueError(f"uri scheme {scheme!r} is not one of {sorted(NETWORK_SCHEMES | {IN_PROCESS_SCHEME})}")
        if scheme in SINGLE_NODE_SCHEMES and self.tls != (scheme == "async+valkeys"):
            raise ValueError(
                "tls on a single-node store is said by its scheme: async+valkeys:// with tls, async+valkey:// without"
            )
        if self.identity == "aws_iam":
            if scheme == IN_PROCESS_SCHEME:
                raise ValueError("identity aws_iam needs a network store uri")
            for name in ("user_id", "cache_name"):
                if not getattr(self, name):
                    raise ValueError(f"identity aws_iam needs {name}")
            if not self.tls:
                raise ValueError("identity aws_iam needs tls")
        return self


def check_store_allowed_in(settings: RateLimitStoreSettings, environment: str) -> None:
    """Refuse a network store without authentication outside local and ci."""
    network = uri_scheme(settings.uri) in NETWORK_SCHEMES
    if network and settings.identity == "none" and environment not in UNAUTHENTICATED_ENVIRONMENTS:
        raise SettingError(
            "rate_limit_store.identity",
            f"a network store without authentication is accepted only in {sorted(UNAUTHENTICATED_ENVIRONMENTS)}, not {environment}",
        )


@lru_cache(maxsize=1)
def get_rate_limit_store_settings() -> RateLimitStoreSettings:
    """Singleton provider for the rate-limiter store settings."""
    return RateLimitStoreSettings()
