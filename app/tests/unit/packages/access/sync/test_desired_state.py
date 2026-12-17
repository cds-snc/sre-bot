"""DirectoryMembershipBuilder's managed-group decisions over the directory capability's fake.

Covers the feature-side decisions the DirectoryProvider does not make: canonical
email/slug resolution, managed-domain filtering, and group-key composition. The
directory is the capability's in-memory fake, seeded with groups and members, with a
scripted answer only where a test needs one the real source would not give;
assertions read its call record (decisions/testing.md: never MagicMock).
"""

import pytest

from capabilities.directory.adapters.in_memory import InMemoryDirectoryProvider, Scripted
from capabilities.directory.api import DirectoryGroup, DirectoryMember
from contracts.operations import OperationResult, OperationStatus
from packages.access.common.config import EntitlementRule
from packages.access.common.group_policy import ManagedGroupPolicy
from packages.access.sync.desired_state import DirectoryMembershipBuilder
from packages.access.sync.policies import EffectivePlatformPolicy

# ---------------------------------------------------------------------------
# Fakes and factories
# ---------------------------------------------------------------------------


AUTHN_KEY = "sg-aws-authn@example.com"
AUTHN_MEMBERS = {AUTHN_KEY: [DirectoryMember(email="user@example.com")]}


def make_directory(
    groups: tuple[DirectoryGroup, ...] = (),
    members: dict[str, list[DirectoryMember]] | None = None,
    **results: Scripted,
) -> InMemoryDirectoryProvider:
    """The capability's fake over the given groups and members, with scripted answers by method name."""
    return InMemoryDirectoryProvider(groups=groups, members=members, results=results)


def keys(directory: InMemoryDirectoryProvider, method: str) -> list[str]:
    """The first argument of each recorded call to the method: the key it was asked for."""
    return [args[0] for name, args in directory.calls if name == method]


def foreign_group(key: str, group: DirectoryGroup) -> Scripted:
    """A get_group answer returning a group outside the managed domain for one key, a defence the real source never needs."""
    return lambda group_key: OperationResult.success(data=group) if group_key == key else None


def make_policy() -> ManagedGroupPolicy:
    return ManagedGroupPolicy(prefix="sg-", domain="example.com")


def make_group(
    slug: str,
    email: str | None = None,
    aliases: tuple[str, ...] = (),
    provider_group_id: str = "gid-001",
) -> DirectoryGroup:
    return DirectoryGroup(
        group_email=email if email is not None else f"{slug}@example.com",
        group_slug=slug,
        provider_group_id=provider_group_id,
        aliases=aliases,
    )


def make_rule(slug: str, entitlement_id: str) -> EntitlementRule:
    return EntitlementRule(group_slug=slug, entitlement_id=entitlement_id)


def make_effective(rules: list[EntitlementRule] | None = None) -> EffectivePlatformPolicy:
    return EffectivePlatformPolicy(
        platform="aws",
        authn_group_slug="sg-aws-authn",
        authn_removal_mode="delete",
        entitlement_rules=rules or [],
    )


def make_builder(directory: InMemoryDirectoryProvider) -> DirectoryMembershipBuilder:
    return DirectoryMembershipBuilder(directory, make_policy())


AUTHN_GROUP = make_group("sg-aws-authn", provider_group_id="gid-authn")


# ---------------------------------------------------------------------------
# build_user_state_from_effective — list-shaped: omit out-of-domain groups
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_user_state_should_omit_out_of_domain_group_from_user_groups():
    directory = make_directory(
        (AUTHN_GROUP,),
        AUTHN_MEMBERS,
        get_user_groups=OperationResult.success(
            data=[
                make_group("sg-aws-admins"),
                make_group("sg-aws-readers", email="sg-aws-readers@other-tenant.com"),
            ]
        ),
    )
    builder = make_builder(directory)
    effective = make_effective(
        [
            make_rule("sg-aws-admins", "admins"),
            make_rule("sg-aws-readers", "readers"),
        ]
    )

    result = builder.build_user_state_from_effective("user@example.com", effective)

    assert result.is_success
    assert result.data is not None
    assert [rule.entitlement_id for rule in result.data.required_entitlements] == ["admins"]


@pytest.mark.unit
def test_build_user_state_should_match_rules_on_alias_preferred_canonical_slug():
    directory = make_directory(
        (AUTHN_GROUP,),
        AUTHN_MEMBERS,
        get_user_groups=OperationResult.success(
            data=[
                make_group(
                    "legacy-admins",
                    email="legacy-admins@example.com",
                    aliases=("sg-aws-admins@example.com",),
                )
            ]
        ),
    )
    builder = make_builder(directory)
    effective = make_effective([make_rule("sg-aws-admins", "admins")])

    result = builder.build_user_state_from_effective("user@example.com", effective)

    assert result.is_success
    assert result.data is not None
    assert [rule.entitlement_id for rule in result.data.required_entitlements] == ["admins"]


# ---------------------------------------------------------------------------
# _check_group_membership — get-shaped: composed key and domain-mismatch error
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_user_state_should_fetch_authn_group_by_composed_group_key():
    directory = make_directory((AUTHN_GROUP,), AUTHN_MEMBERS)
    builder = make_builder(directory)

    builder.build_user_state_from_effective("user@example.com", make_effective())

    assert keys(directory, "get_group") == [AUTHN_KEY]


@pytest.mark.unit
def test_build_user_state_should_error_when_authn_group_is_outside_managed_domain():
    directory = make_directory(
        get_group=foreign_group(
            AUTHN_KEY,
            make_group("sg-aws-authn", email="sg-aws-authn@other-tenant.com", provider_group_id="gid-authn"),
        )
    )
    builder = make_builder(directory)

    result = builder.build_user_state_from_effective("user@example.com", make_effective())

    assert not result.is_success
    assert result.error_code == "DIRECTORY_GROUP_DOMAIN_MISMATCH"


@pytest.mark.unit
def test_build_user_state_should_fall_back_to_default_message_when_user_groups_error_has_none():
    """A user-groups lookup error with no message yields a fixed operator message.

    The fake returns an authn member, then a get_user_groups error built with
    message=None; the forwarded error keeps its status and error_code and only
    fills in the missing message.
    """
    directory = make_directory(
        (AUTHN_GROUP,),
        AUTHN_MEMBERS,
        get_user_groups=OperationResult(
            status=OperationStatus.TRANSIENT_ERROR,
            message=None,
            error_code="RATE_LIMITED",
        ),
    )
    builder = make_builder(directory)

    result = builder.build_user_state_from_effective("user@example.com", make_effective())

    assert result.status == OperationStatus.TRANSIENT_ERROR
    assert result.message == "User groups lookup failed"
    assert result.error_code == "RATE_LIMITED"


@pytest.mark.unit
def test_build_user_state_should_check_membership_against_canonical_alias_email():
    directory = make_directory(
        (
            make_group(
                "legacy-authn",
                email="legacy-authn@example.com",
                aliases=(AUTHN_KEY,),
                provider_group_id="gid-authn",
            ),
        ),
        AUTHN_MEMBERS,
    )
    builder = make_builder(directory)

    builder.build_user_state_from_effective("user@example.com", make_effective())

    assert keys(directory, "check_membership") == [AUTHN_KEY]


# ---------------------------------------------------------------------------
# build_platform_state_from_effective — get-shaped: propagate domain mismatch
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_platform_state_should_fetch_groups_by_composed_group_key():
    directory = make_directory((AUTHN_GROUP, make_group("sg-aws-admins")), AUTHN_MEMBERS)
    builder = make_builder(directory)

    result = builder.build_platform_state_from_effective(make_effective([make_rule("sg-aws-admins", "admins")]))

    assert result.is_success
    assert keys(directory, "get_group") == [AUTHN_KEY, "sg-aws-admins@example.com"]


@pytest.mark.unit
def test_build_platform_state_should_error_when_authn_group_is_outside_managed_domain():
    directory = make_directory(
        get_group=foreign_group(
            AUTHN_KEY,
            make_group("sg-aws-authn", email="sg-aws-authn@other-tenant.com", provider_group_id="gid-authn"),
        )
    )
    builder = make_builder(directory)

    result = builder.build_platform_state_from_effective(make_effective())

    assert not result.is_success
    assert result.error_code == "DIRECTORY_GROUP_DOMAIN_MISMATCH"


@pytest.mark.unit
def test_build_platform_state_should_error_when_rule_group_is_outside_managed_domain():
    directory = make_directory(
        (AUTHN_GROUP,),
        AUTHN_MEMBERS,
        get_group=foreign_group("sg-aws-admins@example.com", make_group("sg-aws-admins", email="sg-aws-admins@other-tenant.com")),
    )
    builder = make_builder(directory)

    result = builder.build_platform_state_from_effective(make_effective([make_rule("sg-aws-admins", "admins")]))

    assert not result.is_success
    assert result.error_code == "DIRECTORY_GROUP_DOMAIN_MISMATCH"


@pytest.mark.unit
def test_build_platform_state_should_skip_not_found_rule_group_without_error():
    directory = make_directory((AUTHN_GROUP,), AUTHN_MEMBERS)
    builder = make_builder(directory)

    result = builder.build_platform_state_from_effective(make_effective([make_rule("sg-aws-admins", "admins")]))

    assert result.is_success
    assert result.data is not None
    assert result.data.desired_members_by_entitlement == {}


@pytest.mark.unit
def test_build_platform_state_should_batch_members_by_canonical_alias_email():
    directory = make_directory(
        (
            AUTHN_GROUP,
            make_group("legacy-admins", email="legacy-admins@example.com", aliases=("sg-aws-admins@example.com",)),
        ),
        {**AUTHN_MEMBERS, "sg-aws-admins@example.com": [DirectoryMember(email="user@example.com")]},
    )
    builder = make_builder(directory)

    result = builder.build_platform_state_from_effective(make_effective([make_rule("sg-aws-admins", "admins")]))

    assert result.is_success
    assert result.data is not None
    assert result.data.desired_members_by_entitlement == {"admins": {"user@example.com"}}


# ---------------------------------------------------------------------------
# discover_group_slugs — list-shaped: generic listing plus client-side policy
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_discover_group_slugs_should_exclude_foreign_platform_group(make_runtime_config):
    directory = make_directory(
        list_groups=OperationResult.success(data=[make_group("sg-aws-admins"), make_group("sg-gcp-admins")])
    )
    builder = make_builder(directory)

    result = builder.discover_group_slugs(make_runtime_config(), "aws")

    assert result.is_success
    assert result.data == {"sg-aws-admins"}
    assert keys(directory, "list_groups") == [""]


@pytest.mark.unit
def test_discover_group_slugs_should_omit_out_of_domain_group_without_failing(make_runtime_config):
    directory = make_directory(
        list_groups=OperationResult.success(
            data=[
                make_group("sg-aws-admins"),
                make_group("sg-aws-external", email="sg-aws-external@other-tenant.com"),
            ]
        )
    )
    builder = make_builder(directory)

    result = builder.discover_group_slugs(make_runtime_config(), "aws")

    assert result.is_success
    assert result.data == {"sg-aws-admins"}


@pytest.mark.unit
def test_discover_group_slugs_should_use_alias_preferred_canonical_slug(make_runtime_config):
    directory = make_directory(
        list_groups=OperationResult.success(
            data=[
                make_group(
                    "legacy-admins",
                    email="legacy-admins@example.com",
                    aliases=("sg-aws-admins@example.com",),
                )
            ]
        )
    )
    builder = make_builder(directory)

    result = builder.discover_group_slugs(make_runtime_config(), "aws")

    assert result.is_success
    assert result.data == {"sg-aws-admins"}


@pytest.mark.unit
def test_discover_group_slugs_should_propagate_directory_failure(make_runtime_config):
    directory = make_directory(
        list_groups=OperationResult.error(
            OperationStatus.TRANSIENT_ERROR,
            message="idp unavailable",
            error_code="DIRECTORY_UNAVAILABLE",
        )
    )
    builder = make_builder(directory)

    result = builder.discover_group_slugs(make_runtime_config(), "aws")

    assert not result.is_success
    assert result.status == OperationStatus.TRANSIENT_ERROR
    assert result.error_code == "DIRECTORY_UNAVAILABLE"
    assert result.data is None
