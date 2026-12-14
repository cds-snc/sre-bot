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

- A coordinating incident is an ordinary incident. Products take part through **engagements**, which it owns and which name a product, never a repository. Closing an engagement never closes the incident.
- **Findings** are optional records inside a coordinating incident, for a report with many issues. Each carries a reference to its source. They are never a vulnerability register and nothing is imported from scanners. A finding does not list its products: they are read from its action items.
- **Action items** are the incident's one task record ([incident-management.md](incident-management.md)). Progress per repository lives on them. An item lives on the incident doing the work and carries the root incident's id.
- **An embargo covers the whole incident.** Disclosure dates are tracked and reminded; a date never publishes anything.

### Who may see an incident

One function, `can_view` in the incident feature's `core/`, decides, and every read path calls it. What a caller holds comes from a declared permission ([authorization.md](authorization.md)) or from where a command was run; the check on the incident stays in the feature.

| Incident | Seen by |
| --- | --- |
| Any other | holders of `incident.read` |
| Security incident | its members, and holders of `incident.read_restricted` |
| Under embargo | its members only; no permission bypasses it |

- The security flag is not an embargo: a vendor's incident can be a security incident without being confidential. The flag restricts, the embargo restricts further, so adding the embargo loosens nothing.
- Incident records hold sensitive facts, and only authorised personnel should have access to them ([NIST SP 800-61r3](https://csrc.nist.gov/pubs/sp/800/61/r3/final), RS.AN-06). Access is denied by default and checked on the incident on each request ([OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)).
- `incident.read_restricted` is privileged, so membership is re-checked on every use. A check that cannot be made is a no.
- **Hidden and absent look the same from outside:** one 404 for both ([errors-and-http.md](errors-and-http.md)). A listing gives no total, fills its pages past what it hides and never names a hidden incident in a page token. A record that cannot be read counts as a security incident's. A link between two incidents never shows the title of one the reader may not see.
- Who may lower an incident's protection is organisation policy, so it is configuration with a default: the incident commander, or the declarer when there is none. Anyone who may change the incident may raise it. The **coordinator** is the incident commander of the coordinating incident, not another role.

### Members

- **Membership is what grants access, and members are people** ([people-and-accounts.md](people-and-accounts.md)). It comes from holding a role or from being added. It is checked on each read, never copied to another incident or into a token.
- Membership never changes an IdP or platform group.
- Someone outside the organisation is never a member. The engagement or finding they relate to names them through its source reference, and no personal data is kept for them.
- A list of everyone who was involved, for the postmortem, is another thing and stays optional (DRAFT-15).

### Which values may grow

- Classifications and display values (severity, finding type) may gain values. A reader shows one it does not know as unknown, never as a good state.
- Status, commands and permissions are closed sets. An unknown one is refused and never grants access.

## Consequences

- A read path that skips `can_view` is a leak, so each one needs a test that a hidden incident stays hidden.
- Until membership exists, a responder outside the permission's group works a security incident in Slack and gets a 404 from the API.
- The API hides a security incident, but its Slack channel is created public and its announcement names it. Making that conversation private is a setting of its own (TASK-218) and comes before the API opens to anyone.
- A hidden incident takes slightly longer to answer than a missing one, because the permission is checked. Incident ids are opaque, so there is nothing to guess with.
- A listing may read more records than it returns. Open incidents are few, so this stays small.

## Checks

- Tests: every combination of viewer and flag (`app/tests/unit/features/incident/core/test_incident_core_visibility_decide.py`).
- Tests: a hidden, an unreadable and an unknown incident answer identically, and a listing's pages and tokens reveal no hidden incident (`app/tests/unit/features/incident/response/test_incident_response_read_visible.py`, `test_incident_response_api_read_routes.py`).
- grep: no task or action-item record type outside the incident feature's `core/`.

## Migration

Ticket: TASK-165. Tolerated until it closes:

- the Slack and AI reads that do not call `can_view` yet;
- no members, engagements, findings or embargo, so only the two permissions decide;
- anyone who passes the incident's command check may turn the security flag off.

**Changes:**
- 2026-12-14: Accepted (TASK-165.2 plan v2, human).
