---
id: TASK-209
title: >-
  Slack app manifest as code: scopes and app settings reviewed in the repo, with
  a scope check
status: To Do
assignee: []
created_date: '2026-12-10T14:55:00Z'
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
