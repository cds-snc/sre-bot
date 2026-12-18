"""The in-memory directory answers as the real source does over seeded users, groups and members.

The fake is built from the capability's public types only and exercised through the
``DirectoryProvider`` Protocol, so these tests pin the rules every consumer's tests rely on:
lowercased emails, NOT_FOUND for an unknown user or group, direct memberships for
``get_user_groups``, nested membership for ``check_membership``, scripted results and the
call record.
"""

from typing import Any

from capabilities.directory.adapters.in_memory import InMemoryDirectoryProvider
from capabilities.directory.api import (
    DirectoryGroup,
    DirectoryMember,
    DirectoryProvider,
    DirectoryUser,
)
from contracts.operations import OperationResult, OperationStatus

ALICE = DirectoryUser(email="alice@example.com", provider_user_id="u-alice", is_active=True)
BOB = DirectoryUser(email="bob@example.com", provider_user_id="u-bob", is_active=False)
SRE = DirectoryGroup(group_email="sre@example.com", group_slug="sre", provider_group_id="g-sre")
OPS = DirectoryGroup(group_email="ops@example.com", group_slug="ops", provider_group_id="g-ops")
ALL = DirectoryGroup(group_email="all-staff@example.com", group_slug="all-staff", provider_group_id="g-all")


def _directory(**kwargs: object) -> InMemoryDirectoryProvider:
    """A directory where alice is in sre, sre is nested in all-staff, and ops is empty."""
    return InMemoryDirectoryProvider(
        users=[ALICE, BOB],
        groups=[SRE, OPS, ALL],
        members={
            "sre@example.com": [DirectoryMember(email="Alice@Example.com", member_type="USER")],
            "all-staff@example.com": [DirectoryMember(email="sre@example.com", member_type="GROUP")],
        },
        **kwargs,  # type: ignore[arg-type]
    )


def test_fake_satisfies_the_directory_protocol() -> None:
    """The fake subclasses the Protocol, so the fake-coverage check counts it."""
    assert isinstance(_directory(), DirectoryProvider)
    assert issubclass(InMemoryDirectoryProvider, DirectoryProvider)


def test_get_user_matches_case_insensitively_and_reports_unknown_users_not_found() -> None:
    """A seeded user is found by any casing; anyone else is NOT_FOUND."""
    directory = _directory()

    found = directory.get_user("ALICE@example.com")
    missing = directory.get_user("carol@example.com")

    assert found.is_success and found.data == ALICE
    assert missing.status is OperationStatus.NOT_FOUND


def test_a_group_is_found_by_any_alias_and_its_members_seeded_under_an_alias_are_its_own() -> None:
    """Like Google's group key, an alias reads the same group, its members and its membership."""
    legacy = DirectoryGroup(
        group_email="legacy-admins@example.com",
        group_slug="legacy-admins",
        provider_group_id="g-legacy",
        aliases=("sg-admins@example.com",),
    )
    directory = InMemoryDirectoryProvider(
        groups=[legacy], members={"sg-admins@example.com": [DirectoryMember(email="alice@example.com")]}
    )

    assert directory.get_group("SG-admins@example.com").data == legacy
    assert [member.email for member in directory.get_group_members("legacy-admins@example.com").data or []] == [
        "alice@example.com"
    ]
    membership = directory.check_membership("sg-admins@example.com", "alice@example.com").data
    assert membership is not None and membership.is_member and membership.group_email == "legacy-admins@example.com"


def test_list_users_filters_by_email_prefix_and_honours_the_limit() -> None:
    """An empty query lists everyone; a bare string matches an email prefix; the limit truncates."""
    directory = _directory()

    assert directory.list_users().data == [ALICE, BOB]
    assert directory.list_users("bo").data == [BOB]
    assert directory.list_users(limit=1).data == [ALICE]


def test_group_reads_return_seeded_groups_and_members_with_lowercased_emails() -> None:
    """Members come back lowercased and filtered by type; an unknown group is NOT_FOUND."""
    directory = _directory()

    assert directory.get_group("SRE@example.com").data == SRE
    assert directory.get_group("nope@example.com").status is OperationStatus.NOT_FOUND
    members = directory.get_group_members("sre@example.com")
    assert [member.email for member in members.data or []] == ["alice@example.com"]
    assert directory.get_group_members("all-staff@example.com", include_member_types={"USER"}).data == []
    assert directory.get_group_members("nope@example.com").status is OperationStatus.NOT_FOUND


def test_list_groups_matches_an_email_prefix_like_the_google_adapter() -> None:
    """A bare query matches the group email's prefix, as the Google adapter's email:<query>* does."""
    directory = _directory()

    assert directory.list_groups().data == [SRE, OPS, ALL]
    assert directory.list_groups("s").data == [SRE]
    assert directory.list_groups(limit=2).data == [SRE, OPS]


def test_list_groups_with_members_pairs_each_group_with_its_members() -> None:
    """Every matching group is paired with its members; empty groups are included."""
    payload = _directory().list_groups_with_members(query="o").data

    assert payload is not None
    assert [(item.group, item.members) for item in payload.groups] == [(OPS, ())]
    assert payload.failures == ()


def test_get_user_groups_returns_direct_groups_only() -> None:
    """Membership through a nested group is not expanded, as the real inverse lookup does."""
    assert _directory().get_user_groups("alice@example.com").data == [SRE]


def test_check_membership_follows_nested_groups() -> None:
    """A user in a group nested inside another is a member of both."""
    directory = _directory()

    nested = directory.check_membership("all-staff@example.com", "alice@example.com").data
    outside = directory.check_membership("ops@example.com", "alice@example.com").data

    assert nested is not None and nested.is_member and nested.provider_group_id == "g-all"
    assert outside is not None and not outside.is_member


def test_add_and_remove_group_member_change_what_later_reads_see() -> None:
    """A write is visible to the next read, as the provider's own state."""
    directory = _directory()

    added = directory.add_group_member("OPS@example.com", "Bob@example.com", role="OWNER")
    assert added.data == DirectoryMember(email="bob@example.com", member_type="USER", role="OWNER")
    assert directory.check_membership("ops@example.com", "bob@example.com").data.is_member  # type: ignore[union-attr]

    assert directory.remove_group_member("ops@example.com", "bob@example.com").is_success
    assert directory.get_group_members("ops@example.com").data == []


def test_get_group_members_batch_maps_every_key_and_unknown_groups_to_empty_lists() -> None:
    """The batch answers every requested key; a group with no members maps to an empty list."""
    batch = _directory().get_group_members_batch(["sre@example.com", "ops@example.com", "nope@example.com"]).data

    assert batch is not None
    assert [member.email for member in batch["sre@example.com"]] == ["alice@example.com"]
    assert batch["ops@example.com"] == []
    assert batch["nope@example.com"] == []


def test_a_scripted_result_replaces_the_seeded_answer_and_every_call_is_recorded() -> None:
    """A test injects an outage per method; the call record lists each method and its arguments."""
    outage: OperationResult[list[DirectoryGroup]] = OperationResult.transient_error(message="down")
    directory = _directory(results={"list_groups": outage})

    assert directory.list_groups("s") is outage
    assert directory.warmup().is_success and directory.health_check().is_success
    assert directory.calls == [("list_groups", ("s", None)), ("warmup", ()), ("health_check", ())]


def test_a_scripted_function_answers_per_call_and_none_falls_back_to_the_seeded_answer() -> None:
    """A test scripts one key's answer and leaves the others to the seeded directory."""
    foreign = DirectoryGroup(group_email="sre@other.example", group_slug="sre", provider_group_id="g-x")
    directory = _directory(
        results={
            "get_group": lambda key: OperationResult.success(data=foreign) if key == "sre@example.com" else None,
        }
    )

    assert directory.get_group("sre@example.com").data == foreign
    assert directory.get_group("ops@example.com").data == OPS


def test_member_type_filters_are_normalised_and_an_empty_filter_is_refused_like_the_google_adapter() -> None:
    """``{" user "}`` reads users as ``{"USER"}`` does; an empty filter is a permanent DIRECTORY_MEMBER_TYPES_INVALID."""
    directory = _directory()

    users = directory.get_group_members("sre@example.com", include_member_types={" user "})
    refused: list[OperationResult[Any]] = [
        directory.get_group_members("sre@example.com", include_member_types={" "}),
        directory.list_groups_with_members(include_member_types=set()),
        directory.get_group_members_batch(["sre@example.com"], include_member_types=set()),
    ]

    assert [member.email for member in users.data or []] == ["alice@example.com"]
    for result in refused:
        assert result.status is OperationStatus.PERMANENT_ERROR
        assert result.error_code == "DIRECTORY_MEMBER_TYPES_INVALID"


def test_the_batch_answers_under_normalised_group_keys() -> None:
    """A key sent as `` SRE@Example.com `` comes back as ``sre@example.com``, as the contract requires."""
    batch = _directory().get_group_members_batch([" SRE@Example.com "]).data

    assert batch is not None
    assert list(batch) == ["sre@example.com"]
    assert [member.email for member in batch["sre@example.com"]] == ["alice@example.com"]


def test_seeded_emails_and_aliases_come_back_stripped_lowercased_and_without_duplicates() -> None:
    """Every email on a returned value is normalised, aliases included, as the Google adapter's are."""
    group = DirectoryGroup(
        group_email=" Team@Example.com ",
        group_slug="team",
        provider_group_id="g-team",
        aliases=("Alias@EXAMPLE.COM", "alias@example.com ", "team@example.com"),
    )
    directory = InMemoryDirectoryProvider(
        users=[DirectoryUser(email=" Carol@Example.com", provider_user_id="u-carol")], groups=[group]
    )

    found = directory.get_group("alias@example.com").data

    assert found is not None
    assert found.group_email == "team@example.com"
    assert found.aliases == ("alias@example.com",)
    assert directory.get_user("carol@example.com").data.email == "carol@example.com"  # type: ignore[union-attr]


def test_listed_users_carry_the_import_fields_with_the_manager_email_normalised() -> None:
    """Tenant, org unit, archive and guest flags round-trip; the manager's email is stripped and lowercased like any email."""
    carol = DirectoryUser(
        email="carol@example.com",
        provider_user_id="u-carol",
        tenant_id="C0abc123",
        org_unit_path="/Staff",
        archived=True,
        is_guest=True,
        manager_email=" Alice@Example.com ",
    )

    listed = InMemoryDirectoryProvider(users=[carol]).list_users().data or []

    assert len(listed) == 1
    assert (listed[0].tenant_id, listed[0].org_unit_path, listed[0].archived, listed[0].is_guest) == (
        "C0abc123",
        "/Staff",
        True,
        True,
    )
    assert listed[0].manager_email == "alice@example.com"


def test_a_group_is_found_by_its_provider_group_id() -> None:
    group = DirectoryGroup(group_email="bots@example.com", group_slug="bots", provider_group_id="03abc")
    member = DirectoryMember(email="mailbox@example.com", provider_user_id="1001", member_type="USER")
    directory = InMemoryDirectoryProvider(groups=[group], members={"bots@example.com": [member]})

    result = directory.get_group_members("03abc", {"USER"})

    assert result.data == [member]
