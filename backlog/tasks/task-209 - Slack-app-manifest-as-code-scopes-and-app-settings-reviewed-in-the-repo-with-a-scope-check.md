---
id: TASK-209
title: >-
  Slack app manifest as code: scopes and app settings reviewed in the repo, with
  a scope check
status: To Do
assignee: []
created_date: '2026-12-10T14:55:00Z'
updated_date: '2026-12-17T20:21:00Z'
labels:
  - slack
  - platform
dependencies: []
references:
  - decisions/transport-slack.md
  - decisions/dependency-scanning.md
  - decisions/deployment.md
priority: low
type: feature
ordinal: 587000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
PROBLEM
The Slack app's configuration (bot and user scopes, slash commands, interactivity and event URLs, event subscriptions) lives only in the Slack app settings UI. A scope is added by hand, nothing in the repo says which scopes the code needs, and a pull request that starts calling a new Slack method (TASK-208's pins.add needs pins:write) can't show or review the scope change. The dev and production apps can drift apart without anyone noticing.

WHAT AN APP MANIFEST IS
A YAML or JSON document describing a Slack app's whole configuration: display information, features (bot user, slash commands, shortcuts), oauth_config.scopes (bot and user), settings (event subscriptions, interactivity, socket mode, org deploy) and, optionally, message-metadata event schemas. The UI's "App Manifest" page edits the same document. The App Manifest APIs (apps.manifest.create, update, export, validate, delete) work with it and need an app configuration token. That token belongs to a user and a workspace, expires after 12 hours and is rotated with a single-use refresh token (tooling.tokens.rotate). An update replaces the whole configuration, so omitted fields are removed. Adding scopes only takes effect for existing installs after a reinstall. Manifests hold no secrets: tokens and the signing secret are not part of them. Source: docs.slack.dev/app-manifests/configuring-apps-with-app-manifests and docs.slack.dev/reference/app-manifest.

HOW IT HELPS
- Scopes become code: a PR that needs a new scope changes the manifest in the same diff, and review sees it.
- A test can map each Slack Web API method the code calls to its required scope (from the method reference) and fail when the manifest lacks one, catching a missing pins:write before deploy instead of as a runtime missing_scope.
- Dev and production apps are compared against one source; a drift check (apps.manifest.export, then a diff) shows settings changed in the UI.
- Disaster recovery and a new environment's app come from the file (apps.manifest.create, or pasting it in the UI).

INVESTIGATE, THEN PROPOSE (ADR: transport-slack.md gains an "App configuration" section)
1. Export the current production and dev app manifests; confirm they hold no secrets and record how they differ.
2. Where the manifest lives in the repo (one per app, or one template with per-environment values for names and URLs) and who owns it.
3. How changes are applied. Options:
   (a) a human pastes the reviewed manifest in the UI after merge, then reinstalls when scopes changed (no new secret);
   (b) a script run by a human with a short-lived config token (apps.manifest.update, then export and diff);
   (c) full automation: the community Terraform provider solcreek/terraform-provider-slack (manifest lifecycle, import, drift detection). That would put a 12-hour token with a rotating refresh token into CI as a stateful secret, and since terraform applies on push, a merge would change the Slack app. It needs a dependency-scanning.md review for a small community provider.
   Recommendation to test: (a) or (b) first, plus the scope check in CI; (c) only after the token rotation and the provider's maintenance are assessed.
4. The scope check: the method-to-scope map, where it lives, and whether it is generated or hand-kept.
5. Reinstall and approval steps for a scope change (workspace admin approval, if the org requires it), written as a runbook.

SIZE GATE
Investigation and ADR first; the manifest files and the scope check are one PR; any automation is its own task.

COORDINATION
TASK-208 (doc-11 row 18.L14) needs pins:write; until this lands that scope is added by a human in the app settings, then reinstalled.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The current production and dev app manifests are exported, checked for secrets, and their differences recorded in the notes
- [ ] #2 decisions/transport-slack.md gains an App configuration section: the manifest in the repo is the source of truth for scopes and app settings, how a change is applied and reinstalled, and the drift check; with a dated Changes line
- [ ] #3 The manifests are committed and a CI test fails when a Slack Web API method the code calls needs a scope the manifest lacks
- [ ] #4 A runbook names the steps for a scope change: PR, apply, reinstall, admin approval if required, and how to confirm the scope is granted
- [ ] #5 Automation (apps.manifest.update from CI or the Terraform provider) is assessed with its token-rotation and supply-chain costs, and adopted only as its own task
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, 2026-12-15 (v1 questions assessed at program scope the same day) (Lane B, holiday pause; dark: nothing is applied to the Slack apps by this task).

Context read: transport-slack.md (Socket Mode by default; a dev app and the production app share one workspace, told apart by command_prefix), configuration.md (one least-privilege credential per role; non-public values; Slack workspace, channel and group ids are file values; production.toml moves to the organisation's deployment repository), service-accounts.md (bot acts as itself; user token only for what the vendor refuses a bot), governance.md (steps live in docs/runbooks/, the record links to them), deployment.md, toolchain.md, security.md (no rule on Slack scopes: gap), doc-15 and the TASK-168 packet (no slice names a new Slack method; 37.6.2 reuses commands, views and chat.postMessage), TASK-208 (pins.add needs pins:write), TASK-218 (groups:write, groups:read, groups:history added 2026-12-15, H103). Rule (human, 2026-12-11): no test reads a deployment's configuration file.

Survey (2026-12-15): a static scan of non-test app/ code finds 31 Slack Web API methods (chat.*, conversations.*, users.*, usergroups.*, views.*, bookmarks.add, reactions.get, conversations.canvases.create, auth.test), legacy modules included, with no dynamic api_call. The SDK's own source maps each WebClient method to its API name (349 methods), so the scan needs no hand-kept method list. The user token is used only by packages/oncall_sync (usergroups.*). Bolt's say posts through chat.postMessage, and respond uses the response URL (no scope).

Sources (read 2026-12-15): docs.slack.dev/app-manifests/configuring-apps-with-app-manifests (export holds no secret; Slack suggests keeping request URLs private); docs.slack.dev/reference/methods/apps.manifest.update (replaces the whole configuration); docs.slack.dev/reference/methods/tooling.tokens.rotate (12-hour configuration token, single-use refresh token, beta); docs.slack.dev/app-management/distribution (scope changes need a reinstall); docs.slack.dev/admins/managing-app-approvals (admin approval of new scopes); each method's page, served as markdown with its scopes in front matter (docs.slack.dev/reference/methods/<method>.md). slackapi/slack-api-specs is archived (2024) and predates granular scopes, so it is not used.

Decisions (recommended, for approval)
D1 Where. Two plain manifest files beside the deployment's configuration, one per ENVIRONMENT value that runs Slack: app/config/slack/production.manifest.yaml and app/config/slack/local.manifest.yaml (the dev app). ci runs no Slack, so it has none. They are deployment files: they move with production.toml to the organisation's deployment repository. No template: the files are what a human pastes into, or diffs against, the app settings page. The export is committed as is.
D2 Dev and production differ only in the app name, the bot's display name, the description and the slash command names (/dev-sre and /sre, from command_prefix). Scopes, event subscriptions, interactivity and socket_mode are the same, so the dev app runs every path production does. The check enforces this: each manifest is checked against the code on its own, and its socket_mode_enabled must equal [slack_transport] socket_mode in that environment's file. Differences found at export are recorded in the notes. A scope only production holds is a finding (D4 baseline), not a tolerated difference.
D3 Non-public. Neither manifest holds a secret (Slack). The app id is not in the body. In Socket Mode there are no request URLs. If the export has a URL (redirect, events, interactivity) that is not already public, or a contact address, it is classified under configuration.md's non-public rule before anything is committed (the agent stops and asks). Workspace ids stay file values (configuration.md).
D4 The check. bin/check_slack_manifest.py, run by `make check-deploy-configuration` for production and local, which ci_code.yml already runs, so .github/ is unchanged. It is a tooling check, not a pytest test that reads a deployment file. It does four things:
  (a) Scan non-test app/ code with ast for attribute names that are WebClient methods (names mapped to API methods from slack_sdk's own source at run time, so an SDK upgrade cannot leave the list stale) and literal api_call("x.y") strings. A non-literal api_call fails, naming the line.
  (b) Look up each method in a hand-kept map, bin/slack_method_scopes.toml: method to the bot scopes this code's use needs (conversation types included: TASK-218's private channels add the groups:* scopes), each entry with its docs URL. A method missing from the map fails, naming the docs page to read. A map entry no code calls fails too, so the map stays exact. The few methods called with the user token are listed by file. A file that builds a user-token client but is not listed fails.
  (c) Fail when a manifest lacks a required scope, naming the method, its call sites and the scope.
  (d) Least privilege, both ways: a manifest scope no called method needs fails unless the map's [scopes_without_method] table justifies it (slash commands, the events the code registers such as reaction_added, the app token's connections:write). Scopes a deployment holds today without a caller are listed beside its manifest (app/config/slack/<environment>.unused-scopes.toml, each with TODO(TASK-<id>) naming its removal task). The list only shrinks: the check fails on an entry that is used or no longer in the manifest. The list is deployment data, so it lives with the manifest, not in app/bin, which holds Slack's facts only. A contract task (label security) removes the scopes after the pause, since removing one is a production change. If the list is empty, there is no task and no file. Precedent: TASK-183 (excess Google delegation scopes: a tolerated divergence in service-accounts.md Migration, removed by its own task).
  Unit tests for the checker use fixture manifests and fixture source under app/tests (app/tests/unit/bin/test_bin_slack_manifest_check.py): a missing scope, an unmapped method, a stale map entry, an unused scope, the baseline, a user-token file, a non-literal api_call, and a socket-mode mismatch.
D5 Apply (assessed, not adopted; AC #5). (a) Adopted: a human applies the merged manifest in the app settings (App Manifest page, paste, save), reinstalls when Slack asks, and diffs a fresh export against the file to detect drift. (b) A human-run script with a short-lived configuration token (apps.manifest.update, then export and diff) saves only the paste. Not now. (c) CI or Terraform: rejected for now. CI would have to keep a 12-hour token and its single-use refresh token (a beta method) as stateful secrets. Terraform applies on push, so a merge would change the Slack app. The community providers are young (solcreek v0.1.0, unpublished; yumemi needs a token store), and admin approval and the reinstall stay human anyway. Revisit when the bot serves a second workspace (OAuth install store) or drift recurs. No task is created.
D6 Runbook docs/runbooks/change-slack-app-scopes.md (governance.md format, owner: SRE team). Adding a scope: one PR changes the code, the map and both manifests, and CI passes. Before the merge, a Slack app collaborator who can install apps applies the PR's manifest to the dev app, reinstalls and tests, then does the same for production. If the workspace's Approve apps setting is on, a workspace admin approves the request before the reinstall. Slack's docs do not say whether an approved app's new scope needs approval again, so the step stays conditional and works for any adopter. At CDS (H103, 2026-12-15) the human added groups:history and reinstalled the same day. The merge comes after that, so the code never runs without its scope. Removing a scope goes the other way: merge the code that stops calling it, then remove the scope from the manifests, apply and reinstall. Confirm the grant on the app's OAuth & Permissions page (the scope is listed and no reinstall banner is shown), then export and diff against the file. The human owns the apply and the reinstall. The agent never holds a configuration token.
D7 ADR. transport-slack.md gains a short App configuration section (within the two-page budget): the manifests in app/config/slack/ are the source of truth for the scopes and the app settings, the check enforces scope coverage both ways, a human applies (D5), the runbook link, the tolerated unused scopes in Migration with their removal task, and a dated Changes line. It also records the shared development app's limit (Q1 below). security.md is unchanged: least privilege for Slack scopes lives with the transport, and configuration.md's per-role credential rule is cited.
D8 Size gate: one PR. About 200 LOC of tooling plus about 60 lines of map data, 2 manifests, the tests, 2 Makefile lines, the ADR section and the runbook (about 9 files). There is no runtime code change. The merge builds an image whose runtime behaviour is unchanged.
D9 Coordination. TASK-208's pin slice adds pins.add, pins:write in both manifests and the map in its own PR, applied by this runbook before its merge. Shared files (Lane A told in doc-11's open decisions first): decisions/transport-slack.md, app/bin/, app/Makefile. .github/ is untouched.

Program-scope assessment of v1's questions (2026-12-15)
Q1 One shared dev app or one per developer: settled by a prior decision, with a gap found. app/config/local.toml (TASK-111.9) names "the development Slack app every development environment shares", with its tokens in the repository's Codespaces secrets. transport-slack.md's command namespacing (/dev-sre) separates dev from production only. Gap: Slack's Socket Mode page (docs.slack.dev/apis/events-api/using-socket-mode, read 2026-12-15) says "up to 10 open WebSocket connections" and "each payload may be sent to any of the connections". So when two developers (or both lanes' Codespaces) run the dev bot at once, one person's /dev-sre or button click can be handled by the other's code. No ADR, task or doc covers it. Fix within TASK-209: one manifest, local.manifest.yaml, for the shared app; the App configuration section states the limit: one running dev bot per app, or a developer creates their own app from local.manifest.yaml (another name and command prefix, own Codespaces or .env tokens). Whether the runbook also carries that how-to is the human's choice (below). No new task.
Q2 Admin approval: not an ADR question. The runbook step is conditional (D6), and H103 shows CDS's practice. Nothing to ask.
Q3 Unused production scopes: settled by precedent (TASK-183; shrink-only baselines in app/bin/baselines). The list sits with the manifest as deployment data (D4 (d)), and a contract task removes the scopes after the pause, only if the list is not empty.
AC #3 wording: required by configuration.md Checks ("A deployment's file is parsed and validated by make check-deploy-configuration, never by a test") and the human's rule of 2026-12-11. Reworded as below.
Left for the human: Q1b: does the runbook carry the 'create your own development app from local.manifest.yaml' how-to (recommended: yes, a short section, once a per-developer command prefix is confirmed to override from the environment at implementation; otherwise the ADR line only)?

Steps
1. Human: export both manifests (UI, no token) to tmp/task-209/ in the Lane B worktree (ignored). The agent checks them for secrets and non-public values (D3), records the differences and confirms TASK-218's groups:* scopes are present (AC #1).
2. TDD: checker tests on fixtures, then bin/check_slack_manifest.py, bin/slack_method_scopes.toml (31 methods, scopes from each method's docs page), the baseline, and the Makefile lines.
3. Commit the two exports unchanged, run make check-deploy-configuration, and fill the map until both environments pass (AC #3).
4. ADR section and runbook (AC #2, #4); D5 in the notes (AC #5).
5. Gates: ruff and targeted tests, then make checks, full mypy, full pytest, sequentially.
Proposed AC #3 wording: 'The manifests are committed and a CI check (make check-deploy-configuration) fails when a Slack Web API method the code calls needs a scope the manifest lacks, or the manifest holds a scope no caller needs and nothing justifies'.

Rollback: one git revert. Nothing is applied to Slack.
Change notice: a contributor notice (no action needed) about the new check and the runbook, drafted with the PR. No user announcement.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 (human): plan v2 approved (Q1b yes); implementation deferred until doc-11's Work queue and Configuration tail and doc-15's coordinated-incidents map are done (doc-11 Deferred section). Reason: the manifest as code is optional next to the incident scope; TASK-208's pin uses the human Slack app step (pins:write, then reinstall) meanwhile. Status stays To Do; neither lane takes it until the human re-queues it.

2026-12-17 (TASK-83.6 plan v2, human-approved): the method-to-scope map gains users.list (the users read scope, and the users email read scope for profile.email); TASK-83.19 may add migration.exchange.
<!-- SECTION:NOTES:END -->
