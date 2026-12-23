---
status: Accepted
date: 2026-12-14
applies: target
scope: One incident that many product teams take part in, what findings and action items belong to, who may see an incident, who its members are, and which of its values may grow.
---

# Incident Coordination

## Context

An incident today has one conversation and one team. A vulnerability, a leaked credential or a platform outage involves many teams, some of their products have no repository, and some of these incidents must not be visible to everyone. The incident record ([incident-management.md](incident-management.md)) holds a security flag, but until this record the flag limited only what reaches an AI model: no rule said who may see a security incident, and no read path outside Slack existed.

The rules below were checked against six cases: a CVE, a compromised credential, a shared-platform outage, a vendor's incident, a privacy breach, and a vulnerability or penetration-test report with many findings.

## Decision

### One incident per event

- A coordinating incident is an ordinary incident. Products take part through **engagements**, which it owns and which name a product ([product-catalog.md](product-catalog.md)), never a repository. Closing an engagement never closes the incident.
- **What no product team owns is engaged as `unowned`**, held by the coordinator with its reason, so it stays visible until someone takes it. An engagement never targets a person.
- **The affected assets of an engagement are records of their own**, never a list on it. A person confirms each one, whoever proposed it.
- **Findings** are optional records inside a coordinating incident, for a report with many issues. Each carries a reference to its source. They are never a vulnerability register and nothing is imported from scanners. A finding does not list its products: they are read from its action items.
- **Action items** are the incident's one task record ([incident-management.md](incident-management.md)). Progress per repository lives on them. An item lives on the incident doing the work and carries the root incident's id.
- **An embargo covers the whole incident.** Disclosure dates are tracked and reminded; a date never publishes anything.
- **Tracking stays as confidential as the incident.** While an incident has the security flag or an embargo, no issue is created in a public repository and none of its text is sent there. The repository's visibility is read at that moment, and one that cannot be read counts as public.

### Who may see an incident

One function, `can_view` in the incident feature's `core/`, decides, and every read path calls it. What a caller holds comes from a declared permission ([authorization.md](authorization.md)) or from where a command was run; the check on the incident stays in the feature.

| Incident | Seen by |
| --- | --- |
| Any other | holders of `incident.read` |
| Security incident | its members, and holders of `incident.read_restricted` |
| Under embargo | its members only; no permission bypasses it |

- The security flag is not an embargo: a vendor's incident can be a security incident without being confidential. The flag restricts, the embargo restricts further, so adding the embargo loosens nothing.
- Incident records hold sensitive facts, and only authorised personnel should have access to them ([NIST SP 800-61r3](https://csrc.nist.gov/pubs/sp/800/61/r3/final), RS.AN-06). Access is denied by default and checked on the incident on each request ([OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)).
- `incident.read_restricted` is privileged, so the IdP role behind it is re-checked with the IdP on every use. A check that cannot be made is a no.
- **Hidden and absent look the same from outside:** one 404 for both ([errors-and-http.md](errors-and-http.md)). A listing gives no total, fills its pages past what it hides and never names a hidden incident in a page token. A record that cannot be read counts as a security incident's. A link between two incidents never shows the title of one the reader may not see.
- **In chat, the conversation decides.** A command run in the incident's own conversation may read that incident, for a person and for the AI writer alike: a command carries the id of the conversation it was typed in ([Slack](https://docs.slack.dev/interactivity/implementing-slash-commands/)), and only a private conversation's members can open it ([Slack](https://slack.com/help/articles/360017938993-What-is-a-channel)). A public conversation is therefore open to the whole workspace, whatever the flag says.
- **A security incident's conversation is private where the organisation says so**: `[incident_response] security_incident_conversation` is `public` (the default) or `private`. A private one is never replaced by a public one: when the platform refuses it, the incident has no conversation and the declarer is told. The declarer, the security and administrator groups and the people on call are invited; its announcement says only that a security incident is open and whom to ask. What the setting protects is the exchanges and their history. The incident list stays open to the organisation and shows security incidents like any other.
- Turning the flag on never converts a public conversation: on Slack only a workspace owner or admin, or a channel manager, can ([Slack](https://slack.com/help/articles/213185467-Convert-a-channel-to-private-or-public)). The bot asks for it in the conversation.
- Who may lower an incident's protection is organisation policy, so it is configuration with a default: turning the security flag off needs a role named in `[incident_response] security_flag_change_roles`, by default the incident commander, or the declarer when nobody holds one. Anyone who may change the incident may raise it. Each change is announced in the conversation and logged with who made it. The **coordinator** is the incident commander of the coordinating incident, not another role.

### Members

- **Membership is what grants access, and members are people** ([people-and-accounts.md](people-and-accounts.md)). It comes from holding a role or from being added. It is checked on each read, never copied to another incident or into a token.
- **Membership from a role is computed, never stored**: a person is a member while one of their linked accounts holds a role on the incident or declared it, read from the incident on each check; only members added by hand are stored, one record per incident and person. A derived grant computed from its source cannot drift from it ([OpenFGA](https://openfga.dev/docs/modeling/building-blocks/usersets)). Once the role fields hold person ids, the check compares them directly.
- **The check reads fresh**: membership is the bot's own record, read on each check, never kept for the role verdict's lifetime, which covers IdP answers only ([authorization.md](authorization.md); [OpenFGA](https://openfga.dev/docs/interacting/consistency)). An inactive person is no member, and a caller who resolves to no person is none.
- **Who may add and remove members is organisation policy**: `[incident_response] member_change_roles`, by default the incident commander, or the declarer when nobody holds one. A member cannot add others, as in comparable tools, where a role holder or a privileged tier grants access ([incident.io](https://docs.incident.io/incidents/private-incidents), [GitHub](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/fix-reported-vulnerabilities/adding-a-collaborator-to-a-repository-security-advisory)). A privileged permission for the security tier waits until a chat caller can hold a declared permission. Each add and remove is audited (`incident.member.add`, `incident.member.remove`, [observability.md](observability.md)).
- Membership never changes an IdP group or a platform user group. In a private incident conversation the bot invites a member added by hand and removes one taken off, after the membership write; a refusal by the platform is told to whoever made the change and never undoes it ([incident.io](https://docs.incident.io/incidents/private-incidents), [Rootly](https://docs.rootly.com/incidents/private-incidents/manage-via-slack)). A public conversation is open to the workspace and is left as it is; role changes are not synced.
- Someone outside the organisation is never a member. The engagement or finding they relate to names them through its source reference, and no personal data is kept for them.
- A list of everyone who was involved, for the postmortem, is another thing and stays optional (DRAFT-15).

### Which values may grow

- Classifications and display values (severity, finding type) may gain values. A reader shows one it does not know as unknown, never as a good state.
- Status, commands and permissions are closed sets. An unknown one is refused and never grants access.

## Consequences

- A read path that skips `can_view` is a leak, so each one needs a test that a hidden incident stays hidden.
- Until membership exists, a responder outside the permission's group works a security incident in Slack and gets a 404 from the API.
- The API hides a security incident, but the incident list still shows its title and links to everyone who can open the sheet (accepted, TASK-218).
- An incident flagged after it was declared keeps its public conversation, and the announcement that names it, until a person acts.
- The role check stops a mistake, not a determined responder: anyone in the incident's conversation can assign roles, so someone can make themselves commander first. Both steps are visible in the conversation.
- A hidden incident takes slightly longer to answer than a missing one, because the permission is checked. Incident ids are opaque, so there is nothing to guess with.
- A listing may read more records than it returns. Open incidents are few, so this stays small.

## Checks

- Tests: every combination of viewer and flag (`app/tests/unit/features/incident/core/test_incident_core_visibility_decide.py`).
- Tests: a hidden, an unreadable and an unknown incident answer identically, and a listing's pages and tokens reveal no hidden incident (`app/tests/unit/features/incident/response/test_incident_response_read_visible.py`, `test_incident_response_api_read_routes.py`).
- Test: each use of a store method that returns incident data goes through the policy or is listed with the reason it may not (`app/tests/unit/features/incident/core/test_incident_core_visibility_read_paths.py`).
- Tests: only a configured role, or the declarer when none is held, turns the security flag off (`app/tests/unit/features/incident/response/test_incident_response_fields_update.py`).
- Tests: a private request never creates or reuses a public conversation, and its announcement names no title, product or conversation (`app/tests/unit/features/incident/response/test_incident_response_conversation_ensure.py`, `test_incident_response_declare_run.py`, `test_incident_response_declare_texts.py`).
- grep: no task or action-item record type outside the incident feature's `core/`.

## Migration

Ticket: TASK-165. Tolerated until it closes:

- no members, engagements, findings or embargo, so only the two permissions and the conversation decide;
- no tracking issue is created from an incident yet (TASK-147), so nothing enforces the confidentiality rule.

**Changes:**
- 2026-12-14: Accepted (TASK-165.2 plan v2, human).
- 2026-12-14: TASK-165.2.2 (TASK-165.2 plan v2, human): a command reads the incident of the conversation it is run in; turning the security flag off needs a configured role.
- 2026-12-14: TASK-218 (human): a security incident's conversation can be private by configuration; the incident list stays open to the organisation and shows security incidents.
- 2026-12-18: TASK-165.2.7 (plan v2, human): role membership computed on each read and members added by hand stored; a fresh check, an inactive person no member; `member_change_roles`; a private conversation follows the members added by hand; audit events for add and remove.
- 2026-12-23: TASK-165.1 decision session (human): unowned work is an engagement the coordinator holds, never a person; assets are records of their own; tracking issues of a flagged or embargoed incident never reach a public repository.
