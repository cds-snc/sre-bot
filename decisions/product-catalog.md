---
status: Accepted
date: 2026-12-23
applies: target
scope: The products the bot can reach people for, how a product is identified, the file format they are written in, and what changes when Backstage becomes the source.
---

# Product Catalogue

## Context

Incident declare must know who is on call for a product. The legacy answer is a property on the product's Google Drive folder, read by an interim adapter ([incident-management.md](incident-management.md) Migration). The organisation is adopting Backstage as its catalogue, but its entries do not yet cover the products properly, and the bot must run without any external catalogue. Schedule and chat group ids are not public, while many repositories that describe themselves with a `catalog-info.yaml` are.

## Decision

**The catalogue exists for on-call.** It holds the products that have an on-call schedule or a contact, written by hand, and a file with neither is refused. It is not an inventory: the organisation's repositories are neither scanned nor copied into it, and it answers nothing about repositories, teams or owners' members. A reader therefore treats a product it does not hold as an ordinary answer.

**A product is a role an entity plays**: a Backstage **Component** (one deployable service, the usual case) or a **System** (several components run and presented as one service). A System is written only when it groups several components. Every file is a product people can choose, a component beside the system it belongs to included, and nothing is inherited from the system: a component gets a file of its own only when its on-call people or contacts are its own.

**The key is the full entity reference**, `<kind>:<namespace>/<name>` in lowercase, as Backstage asks of references passed between systems ([references](https://backstage.io/docs/features/software-catalog/references)). A component and a system may share a name. A record that stores a reference stores the product's name beside it, because an entity can leave any catalogue: a file is deleted here, and Backstage deletes an entity whose source is gone.

**The files are valid Backstage entities**, provisioned content ([provisioned-content.md](provisioned-content.md)) checked against the bot's model and against Backstage's published schemas. What Backstage has no field for is an annotation under `sre-bot/`: the name in every supported language ([languages.md](languages.md)), the on-call schedule and the contacts. An unknown `sre-bot/` annotation is refused, because a misspelt one would silently leave a product without its people; any other field is accepted and not read. The prefix is the project's name, not a domain: the project owns no lasting one, and these fields never leave the bot's own files.

**A schedule is named, never described.** The file holds a schedule reference ([oncall.md](oncall.md)); whether it exists, and whether it is on-call or a point of contact, is the on-call capability's answer when it is read. A contact is a schedule or a chat group with its system and tenant ([workplace-systems.md](workplace-systems.md) rule 4).

**An owner is a team**, a `group:` reference the catalogue checks for form and does not resolve. A person is refused. An owner grants no access.

**When Backstage becomes the source**, an adapter behind the same contract reads names and owners from its catalogue API. The on-call schedule and contacts stay in the bot's private content, joined by the entity reference, and are never written to Backstage or a public repository. incident.io draws the same line: it syncs teams from Backstage, and the schedules linked to them stay its own ([incident.io](https://docs.incident.io/catalog/backstage)). Repositories, teams and coverage are answered from then on, not before.

**It is a capability**, `app/capabilities/product_catalog/`, since incident is only its first reader. Its reads are asynchronous and return an `OperationResult`, so the later adapter changes no reader.

Rejected: a catalogue of the whole organisation held by the bot (a second inventory to keep, which Backstage is there to be); a format of our own (a migration later for nothing gained now); an SSM parameter (size limits, no review).

## Consequences

- Adding a product or changing its schedule is a reviewed pull request and a deploy.
- A schedule id that does not exist is found when the product's incident is declared, not at boot, so deleting a rotation never stops the app.
- Features that need every product, its repositories or its owner wait for the Backstage adapter.

## Checks

- Tests: a file with no schedule and no contact, a person as owner, a missing language, an unknown `sre-bot/` field or an unknown schedule system is refused, naming the file and field and never the value (`app/tests/unit/capabilities/product_catalog/`).
- Test: the contract's behaviour is the same over the files and the in-memory fake.
- CI (`make check-content-schemas`): every product file is a valid Backstage entity.
- Review: this public repository holds example products only.

## Migration

Ticket: TASK-165.1. Tolerated until it closes:

- declare reads the schedule from the report's Drive folder and the Notify contact from a setting ([incident-management.md](incident-management.md) Migration);
- no product file outside the examples.

**Changes:**
- 2026-12-23: Accepted (TASK-165.1 decision session and TASK-165.1.1 plan v2, human). On-call only for now; Component or System; Backstage's format; on-call fields stay private once Backstage is the source.
