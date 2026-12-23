---
status: Accepted
date: 2026-10-09
applies: now
scope: What the SRE bot is for, which product areas it holds, and when an area would leave for an app of its own.
---

# Product Scope

## Context

The bot was named for site reliability engineering and the root README described it that way, but its surfaces span four areas: incident response (incident, alerts through webhooks, on-call, the usergroup sync), cloud operations (AWS account health, spending, Lambda), platform access (access requests, IdP-to-platform sync and catalog, AWS Identity Center, Google Workspace provisioning) and workplace utilities (talent roles, ATIP requests, secret sharing, IP geolocation, rant). The last two areas are not SRE work, which raises the question of carving them out. The team is one to two people and one organisation runs the bot.

## Decision

**One codebase, one deployable, four named product areas.** The bot is the organisation's internal operations platform; incident response is its first-class area. It is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount. Isolation between areas comes from the plugin architecture, not from repositories: import-linter keeps features independent ([plugin-architecture.md](plugin-architecture.md)), and per-environment enablement ([plugins.md](plugins.md)) switches an area off with a configuration change and no code change (the files ship in the image, so it still deploys).

**Built as a framework another organisation can adopt.** The bot runs for one organisation today, but nothing specific to that organisation belongs in its code: deployment values live in the configuration files ([configuration.md](configuration.md)), behaviour comes from plugins ([plugins.md](plugins.md)): an adopter adds behaviour as feature plugins over the capabilities and `contracts/` that this project maintains, and a new vendor for a capability comes as an adapter inside that capability ([plugin-architecture.md](plugin-architecture.md)), and organisation content (webhook sender mappings and message templates, playbooks, the access catalogue, incident templates) is supplied as data, from provisioned files or managed records ([organisation-content.md](organisation-content.md)). The end state is two repositories: this one holds only the app code, and each organisation configures and deploys its instance from a deployment repository of its own, holding its environment configuration files, its organisation content (team playbooks included) and its deployment code. This organisation's values sit in this repository until then (`app/config/production.toml`, `terraform/`); the split is not scheduled and does not gate the app refactor, but new designs (TASK-167's content locations among them) do not assume the content lives in this repository.

| Area | Packages |
| --- | --- |
| Incident response | `incident`, `webhooks`, `oncall` capability (with the self-managed rotations, an on-call schedule source, and `/sre rotations`, [oncall.md](oncall.md)), `oncall_sync`, `ai_writing` capability, `notify_key_leak` (the GC Notify API-key leak response), `product_catalog` capability ([product-catalog.md](product-catalog.md)) |
| Cloud operations | AWS account health, spending, Lambda surfaces; the `cloud_accounts` capability (AWS, then Azure read-only); findings to owners, guardrail evidence, cost per owner (TASK-230) |
| Platform access | `access` umbrella, AWS Identity Center, Google Workspace provisioning; GitHub, Entra and SCIM platforms, eligibility policies, time-limited and break-glass grants, reviews (TASK-166) |
| Workplace utilities | `talent`, ATIP, `secret`, `geolocate`, `rant` |

**Delegate, don't centralise.** Owners approve, respond to and review their own products, accounts and entitlements; the SRE team sets the policy. Ownership comes from the product catalogue (TASK-165.1), which is decided together with the organisation's Backstage work: the repositories' catalog-info.yml files are its starting point, Backstage as an external source is preferred where an instance has it, and the bot's own list stays the standalone default.

**The GC Cloud Guardrails are the baseline for platform access and cloud operations** ([Manage Access](https://canada-ca.github.io/cloud-guardrails/EN/02_Manage-Access.html): dedicated administrative accounts, just-in-time activation of privileged roles with approval, regular review). Access grants are time-limited and end on their own (TASK-166); cloud operations reads and reports, keeps guardrail evidence and routes findings and cost to owners, and leaves account and subscription creation to the landing-zone owners (TASK-230). Azure is inventory and findings only until an Azure owner asks for more.

**Built, not bought, for incident response.** A commercial incident management platform was compared feature by feature on 2026-12-16 and not adopted: its hosting is outside Canada, its French is partial, it binds an organisation to one chat platform, and per-user pricing does not fit an organisation of this size. The features that fit this direction became tasks over the bot's own capabilities: alert conditions grouped by delivery key (TASK-226), maintenance windows (TASK-227), change events linked to incidents (TASK-228) and internal status subscriptions in both official languages (TASK-229). On-call scheduling is not among them: the paging decision (TASK-146) picks a dedicated scheduler ([oncall.md](oncall.md)).

A capability belongs to the area of its consumers; one used by two or more areas is shared and is switched on its own, not by an area ([plugins.md](plugins.md)).

**An area leaves for an app of its own only when one of three things is true**: a different team owns it, it needs a different release cadence, or it needs a different trust boundary that enablement, its own service account ([service-accounts.md](service-accounts.md)) and its own settings slice cannot provide. None holds today. Talent and ATIP handle personal information about candidates and requesters; their own service accounts, settings slices and enablement keys are the mitigation until an owner outside the team appears.

**Rejected: a second app now.** It would buy independent releases, blast radius and ownership that no one needs yet, and cost a second CI pipeline, deploy, Slack app and command prefix, secrets set, observability stack, dependency stream and decision corpus.

## Consequences

- A new package is assigned an area in this record before it merges, so the question "does this belong here" has a written answer.
- When per-environment enablement lands, keys are grouped by area, so a deployment holding only the first two areas is a configuration diff.
- The root README describes the bot as the operations platform with these areas, not as an SRE tool.
- Nothing a deploying organisation supplies (environment file values, organisation content, deployment code) needs a change to the app repository once the deployment repository exists; until then, such values added here are interim and move with it.

## Checks

- Review: this record's table and the root README name the same four areas (on every PR touching either).
- Review: every new top-level package under `features/` or `capabilities/` appears in the table in the same PR.

**Changes:**
- 2026-10-09: Accepted. One app with four areas and written carve-out criteria.
- 2026-10-23: `user_rotations` is in incident response; area enablement is a configuration change, not a change without a deploy (TASK-112).
- 2026-10-26: the bot is built as a framework another organisation can adopt; organisation-specific content stays out of the code, its pattern decided by TASK-167 (human).
- 2026-10-26: end state recorded: the app repository holds only app code; each organisation configures and deploys its instance from its own deployment repository (configuration files, organisation content, deployment code); not scheduled, the refactor comes first (human).
- 2026-10-28: organisation content's pattern is [organisation-content.md](organisation-content.md) (TASK-167; Accepted 2026-10-28).
- 2026-11-06: a capability used by two or more areas is shared, with its enablement key in `[plugins.shared]` (TASK-114 planning, human).
- 2026-11-19: TASK-25.10.2 (human, 2026-11-19): an adopter extends the platform with feature plugins, and a capability's new vendor is an adapter inside it; the `ai_writing` capability is in incident response.
- 2026-11-30: `notify_key_leak` is in incident response (TASK-37.3.1, human).
- 2026-12-16: direction for small SRE teams at enterprise scale across incident response, cloud estates (AWS, Azure, GitHub) and SaaS access; delegation to owners through the catalogue, decided with the Backstage work; GC Cloud Guardrails as the access and cloud baseline; order: incident work, the paging decision (TASK-146), platform access (TASK-166), cloud operations (TASK-230) (human).
- 2026-12-17: the 2026-12-16 comparison with a commercial incident management platform recorded: not adopted, its fitting features became TASK-226 to TASK-229 (human).
- 2026-12-23: `product_catalog` is in incident response, for on-call only for now; ownership across products still follows the Backstage work (TASK-165.1.1, human).
