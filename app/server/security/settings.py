"""The host's security policy slices: [authorization] (decisions/authorization.md) and [rate_limit] (decisions/security.md).

Roles are keyed by name. Each role grants its permissions to the members of its
identity-provider groups and to its machine principals. Groups are named by
(idp, tenant, group_id) with a display label, never by name: the tenant is the
provider tenant's primary domain and the group id the provider's unique id. No
role is configured by default, so nothing above the authenticated level is
granted. The lifetimes say how long a membership answer is trusted.

A rate limit is written amount/window, such as 60/minute, and checked at boot.
"""

import re
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice
from contracts.security import RatePolicy
from contracts.security.membership import GroupReference, IdentityProviderKind
from contracts.security.permissions import is_permission_id

ROLE_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")
_LIMIT_PATTERN = re.compile(r"([1-9][0-9]{0,8})/(second|minute|hour|day)")
_WINDOW_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}


class GroupEntry(BaseModel):
    """One identity-provider group a role is granted to."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    idp: IdentityProviderKind = Field(description="The identity provider holding the group.")
    tenant: str = Field(min_length=1, description="The primary domain of the provider tenant the group belongs to.")
    group_id: str = Field(min_length=1, description="The provider's unique id of the group, never its name or address.")
    label: str = Field(min_length=1, description="A display name for logs and reviews; never a key.")

    def reference(self) -> GroupReference:
        """The group as the membership contract names it."""
        return GroupReference(self.idp, self.tenant, self.group_id, self.label)


class MachinePrincipalEntry(BaseModel):
    """One workload a role is granted to, named as its trusted issuer names it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    issuer: str = Field(min_length=1, description="The trusted issuer that vouches for the workload.")
    subject: str = Field(min_length=1, description="The workload's subject within that issuer.")
    label: str = Field(min_length=1, description="A display name for logs and reviews; never a key.")


class RoleEntry(BaseModel):
    """One role: the permissions it grants, and the groups and machine principals that hold it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    permissions: tuple[str, ...] = Field(min_length=1, description="The permission ids the role grants.")
    groups: tuple[GroupEntry, ...] = Field(default=(), description="Groups whose members hold the role.")
    machine_principals: tuple[MachinePrincipalEntry, ...] = Field(default=(), description="Workloads that hold the role.")

    @field_validator("permissions")
    @classmethod
    def _well_formed_once_each(cls, permissions: tuple[str, ...]) -> tuple[str, ...]:
        for permission in permissions:
            if not is_permission_id(permission):
                raise ValueError(f"{permission!r} is not a permission id (lowercase dotted segments)")
        if len(set(permissions)) != len(permissions):
            raise ValueError("lists a permission more than once")
        return permissions

    @model_validator(mode="after")
    def _members_once_each(self) -> RoleEntry:
        groups = [(group.idp, group.tenant, group.group_id) for group in self.groups]
        if len(set(groups)) != len(groups):
            raise ValueError("groups lists a group more than once")
        principals = [(principal.issuer, principal.subject) for principal in self.machine_principals]
        if len(set(principals)) != len(principals):
            raise ValueError("machine_principals lists a principal more than once")
        return self


class AuthorizationSettings(ConfigurationSlice):
    """Roles: which groups and workloads hold them, and which permissions they grant."""

    model_config = SettingsConfigDict(toml_table_header=("authorization",), env_prefix="AUTHORIZATION__")

    roles: dict[str, RoleEntry] = Field(
        default_factory=dict,
        description="Roles keyed by name ([a-z][a-z0-9_]*), in the order they are tried.",
    )
    decision_lifetime_seconds: int = Field(
        default=900, ge=300, le=3600, description="Seconds a membership yes is trusted before the IdP is asked again."
    )
    denied_lifetime_seconds: int = Field(
        default=60, ge=1, le=300, description="Seconds a membership no is trusted, so a new member waits at most this long."
    )
    outage_grace_seconds: int = Field(
        default=900,
        ge=0,
        le=900,
        description="Seconds past a lapsed yes that a read permission keeps it while the IdP cannot be read.",
    )
    verdict_cache_max_entries: int = Field(
        default=10000, ge=1, description="Most (identity, role) verdicts one task keeps; the oldest are forgotten first."
    )

    @field_validator("roles")
    @classmethod
    def _role_names(cls, roles: dict[str, RoleEntry]) -> dict[str, RoleEntry]:
        for name in roles:
            if ROLE_NAME_PATTERN.fullmatch(name) is None:
                raise ValueError(f"role name {name!r} must match [a-z][a-z0-9_]*")
        return roles


@lru_cache(maxsize=1)
def get_authorization_settings() -> AuthorizationSettings:
    """Return the process-wide `AuthorizationSettings` singleton."""
    return AuthorizationSettings()


def rate_policy(limit: str, *, scope: str) -> RatePolicy:
    """Read an amount/window limit as the policy counted under scope."""
    match = _LIMIT_PATTERN.fullmatch(limit)
    if match is None:
        raise ValueError(f"{limit!r} is not amount/window, with a window of {', '.join(_WINDOW_SECONDS)}")
    return RatePolicy(amount=int(match[1]), per_seconds=_WINDOW_SECONDS[match[2]], scope=scope)


class RateLimitSettings(ConfigurationSlice):
    """How many requests one caller may make, each limit written amount/window."""

    model_config = SettingsConfigDict(toml_table_header=("rate_limit",), env_prefix="RATE_LIMIT__")

    anonymous: str = Field(
        default="60/minute", description="Per address: requests to public routes, and requests with no token or a refused one."
    )
    principal: str = Field(default="600/minute", description="Per authenticated principal, across addresses.")
    health: str = Field(default="50/minute", description="Per address and health endpoint, counted by each replica.")
    legacy_webhook: str = Field(
        default="300/minute", description="Per webhook id and address on the legacy webhook route, counted by each replica."
    )

    @field_validator("anonymous", "principal", "health", "legacy_webhook")
    @classmethod
    def _readable(cls, limit: str) -> str:
        rate_policy(limit, scope="validation")
        return limit


@lru_cache(maxsize=1)
def get_rate_limit_settings() -> RateLimitSettings:
    """Return the process-wide `RateLimitSettings` singleton."""
    return RateLimitSettings()
