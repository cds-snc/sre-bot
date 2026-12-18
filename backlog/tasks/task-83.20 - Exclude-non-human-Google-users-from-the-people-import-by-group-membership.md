---
id: TASK-83.20
title: Exclude non-human Google users from the people import by group membership
status: Done
assignee: []
created_date: '2026-12-17T23:57:00Z'
updated_date: '2026-12-18T00:41:00Z'
labels:
  - people
dependencies:
  - TASK-83.5
parent_task_id: TASK-83
priority: high
ordinal: 653000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The Google Directory import (TASK-83.5) skips non-human accounts (shared mailboxes, service and integration accounts, the bot's delegated user) by organisational unit. The organisation cannot gather them in one unit: legacy layout constraints, and service accounts need different units for their permissions. Decision N1 (human, 2026-12-17): recognise them instead by membership, direct or nested, of configured Directory groups, which an account can hold alongside any unit and which Entra offers as well (TASK-83.13, TASK-174); the organisational-unit setting goes. #2048 (the unit setting's SSM name) was closed unmerged.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A user who is a member, direct or nested, of a configured non-human group never becomes a person, and an identity whose user joins such a group turns inactive as any out-of-scope identity does
- [x] #2 The groups are an env-only list of Directory group ids (PEOPLE__GOOGLE_NON_HUMAN_GROUPS, an SSM parameter in production), empty by default; an entry holding @ or whitespace is refused when the slice is built
- [x] #3 A configured group the run cannot read, or that does not exist, fails the run before any write
- [x] #4 The organisational-unit setting (google_non_human_org_units) and the code that applies it are removed
- [x] #5 decisions/people-and-accounts.md states the group rule, and TASK-83.13 notes that the Entra import follows it
- [x] #6 Ruff, the targeted tests and mypy pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v1 (2026-12-17). Decision N1 (human, 2026-12-17): non-human Google accounts are recognised by membership of configured Directory groups, not by organisational unit; #2048 closed unmerged.

Program scope (assessed before N1):
- ADR: people-and-accounts.md:39-40 names organisational units (env-only); no ADR covers groups, employee type or custom schemas as a classifier. authorization.md:38 keys groups by (idp, tenant, group_id), never names; authorization.md:40 (features never read membership) governs access decisions, not which users an import reads: the ADR edit says so. configuration.md:45: opaque provider ids such as Drive item ids are non-public, so group ids are env-only too.
- Code: capabilities/directory get_group_members (members.list, includeDerivedMembership=True, adapters/google.py:524) already serves access and authorization in production; service-accounts.md:43-44 grants Groups read. No new scope.
- Upcoming: TASK-83.13 (Entra, no units) and TASK-174 (Graph membership) can follow the same rule. Rejected: employee type (the Admin console field's API mapping is not documented; free text; Entra employeeType is worker kind), custom schema (Workspace schema change, Google-only), units (cannot be laid out).

Steps (one PR, size well under the gate; dark: the setting is empty by default):
1. settings.py: replace google_non_human_org_units with google_non_human_groups: tuple[str, ...] = env_only(...), default (); validator refuses an entry with @ or whitespace and drops duplicates in order. base.toml comment names PEOPLE__GOOGLE_NON_HUMAN_GROUPS.
2. service.py: ImportPolicy.non_human_groups replaces non_human_org_units and is_non_human; IdentityImport.run reads each group's USER members (asyncio.to_thread(directory.get_group_members, group_id, {"USER"})) after the listing and before planning; any failure (NOT_FOUND included) returns that error, nothing written. The plan skips a user whose provider_user_id is in the member set (counted skipped_non_human; an existing identity turns inactive through the existing out_of_scope path). Group ids are never logged.
3. providers.py passes the setting; google_import_job.py unchanged (it logs counts only).
4. terraform/ssm.tf: PEOPLE__GOOGLE_NON_HUMAN_GROUPS in sre_bot_secret_names (task definition and read policy follow the list).
5. Tests: settings (env-only, default empty, refuses @ and whitespace); import runs (direct member skipped and counted; an imported person whose user joins the group turns inactive; unreadable or unknown group fails with no write; empty list reads no group); production names test row moves to the new name; the existing unit tests are deleted with the code.
6. Retire PEOPLE__GOOGLE_NON_HUMAN_ORG_UNITS: RETIRED entry in app/bin/audit_env_names.py ("nothing: replaced by PEOPLE__GOOGLE_NON_HUMAN_GROUPS, never set in SSM"), after a Lane A line in doc-11 (app/bin rule); the human swaps the name in app/.env.example (agent never reads it).
7. Docs: people-and-accounts.md:39-40 (group rule, authorization.md:40 scope note, changelog), people README (setting and put-parameter command), note on TASK-83.13.

Blast radius on merge: terraform creates one SSM parameter with the write-only placeholder and a task-definition revision; running tasks are unchanged until the next deploy. The placeholder is not a JSON list and fails boot, so the human sets the value (`[]` at first) right after the apply and before any other merge deploys. The import stays in dry_run; with groups set, each run adds one members.list call per group (pages of 200). Rollback: revert the code; set the parameter to `[]` (a revert never removes a parameter name, deployment.md).

Rollout (H194): create or choose the group(s), add the non-human accounts (nested groups count), set the SSM value to their ids, read the next dry run (skipped_non_human up, created at the expected count), then the agent's apply PR.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (human): plan v1 and implementation decisions J1-J4 approved as recommended (J1 group ids, J2 unknown group fails the run, J3 fake unchanged, J4 ERROR log now, TASK-231 note).

2026-12-18 J5 (human): a listed user is non-human when its Directory user id equals the id of a USER-type member of a configured group (the member id is the underlying entity's id; Member resource, developers.google.com/workspace/admin/directory/reference/rest/v1/members#Member). Members of other types are ignored. The Google adapter fills DirectoryMember.provider_user_id from the member id for USER members.

2026-12-18 implementation verified: AC trace: #1 test_guests_non_human_group_members_..., test_a_person_whose_user_joins_a_non_human_group_turns_inactive, test_a_group_member_of_another_type_or_with_another_id_is_not_skipped; #2 test_non_human_groups_come_from_the_environment_only, test_a_non_human_group_is_a_bare_group_id, production names row, terraform/ssm.tf; #3 test_a_non_human_group_the_run_cannot_read_fails_it_before_any_write (unreadable, unknown); #4 google_non_human_org_units, ImportPolicy.is_non_human and their tests removed, RETIRED entry in app/bin/audit_env_names.py, app/.env.example regenerated; #5 people-and-accounts.md :39-40, checks and changelog, TASK-83.13 note; #6 ruff clean, people, directory, configuration, bin and people integration tests 1038 passed, make checks OK, full mypy 28 errors in 8 untouched files (baseline), deploy configuration check passed. The Google adapter now fills DirectoryMember.provider_user_id for USER members (J5); group keys stay stripped and lowercased (an existing test pins it; Directory group ids are lowercase).

2026-12-18: the SSM name moved out of #2049 into a terraform-only follow-up PR (task-83.20-ssm-name): a mixed merge starts the deploy and the Terraform Apply together, and the deploy renders from the family's latest revision, which would carry the placeholder secret and fail boot (precedent: #2012 code, then #2011 names).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The Google import recognises non-human accounts by membership, direct or nested, of configured Directory groups (PEOPLE__GOOGLE_NON_HUMAN_GROUPS, env-only, SSM in production), matched on the USER member id; an unreadable or unknown group fails the run before any write. The organisational-unit setting is removed and its name retired. The Google adapter fills provider_user_id for USER members.
<!-- SECTION:FINAL_SUMMARY:END -->
