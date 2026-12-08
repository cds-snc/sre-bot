"""Authorization settings slice, read from the [authorization] table (decisions/authorization.md).

Roles are keyed by name. Each role grants its permissions to the members of its
identity-provider groups and to its machine principals. Groups are named by
(idp, tenant, group_id) with a display label, never by name. No role is
configured by default, so nothing above the authenticated level is granted.
"""

import re
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice
from contracts.security.membership import GroupReference, IdentityProviderKind
from contracts.security.permissions import is_permission_id

ROLE_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")


class GroupEntry(BaseModel):
    """One identity-provider group a role is granted to."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    idp: IdentityProviderKind = Field(description="The identity provider holding the group.")
    tenant: str = Field(min_length=1, description="The provider's tenant the group belongs to.")
    group_id: str = Field(min_length=1, description="The provider's stable id of the group, never its name.")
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
