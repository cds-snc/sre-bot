---
status: Accepted
date: 2026-11-25
applies: target
scope: Which languages a message uses on an instance: shared and generic messages, direct interactions, and how a message in several languages reaches a platform.
---

# Instance Languages

## Context

Three concerns were mixed. **Translation** turns a key and a language into a text ([i18n.md](i18n.md)). **Language policy** decides which languages a message uses. **Layout** decides how a platform shows a message in several languages. Until TASK-193 the policy was code: the pair `("en-US", "fr-FR")`, English first, sat in `server/slack/tenant_guard.py` and two incident entry points, and features joined the lines with a newline before posting a string, against [platform-transports.md](platform-transports.md) (outbound messages are intents).

The set and the order are an organisation's policy, set by its jurisdiction. The TBS Directive on Official Languages for Communications and Services, 6.1.1, puts French first when the issuing office is in Quebec and English first elsewhere ([TBS](https://www.tbs-sct.canada.ca/pol/doc-eng.aspx?id=26164)); the Directive on Official Languages for People Management requires regularly used electronic systems in both languages, and the interface in the language of the user's choice ([TBS](https://tbs-sct.gc.ca/pol/doc-eng.aspx?id=26168)). The Welsh Language Standards place Welsh to be read first on signs but set no order for social posts ([Welsh Government](https://www.gov.wales/welsh-language-standards-communication-and-marketing-guidelines)). GC Notify offers English-first and French-first bilingual templates ([GC Notify](https://notification.canada.ca/features)). Frameworks keep the language list in deployment configuration (Django `LANGUAGES`, Rails `available_locales`). This project is built for other organisations to adopt ([product-scope.md](product-scope.md)), some with one language.

Current state: `[languages] shared` (`server/languages/settings.py`), `LanguagePolicy` and `MultilingualText` (`contracts/languages.py`), the host policy registered as a core service (`server/services.py`). The incident channel notices (status, field, roles, close and the archive button), their private replies and the Slack tenant guard use it.

## Decision

**The instance configures its languages.** `[languages] shared` is an ordered list of one or more languages the app supports (has catalogues for). It is validated statically in the configuration phase: empty, repeated or unsupported entries fail boot. The default is English then French; each deployment sets its own order in its environment file. The jurisdiction's reasoning (for example TBS 6.1.1) lives in that file's comment, never in code.

**Shared and generic messages use the instance's languages, in order.** A post to a shared conversation, a notice to many readers, and the answer to a request whose payload names no language (a legacy button, a block action, an event) are in every configured language, one line per language, each from its own catalogue.

**Direct interactions use the user's language of choice.** A private reply, a direct message and a view follow the language the platform names for the user, matched to a supported language exactly, then on its primary language subtag ([RFC 4647 lookup](https://www.rfc-editor.org/rfc/rfc4647#section-3.4): `fr-CA` to `fr-FR`, `en-GB` to `en-US`), else the instance's first language. The user's choice is not limited to the instance list: a French-speaking user of an English-only instance is answered in French. A view carries its opener's language in its private metadata. A view opened from a block action, whose payload names no language, is such a view: it takes the user's language from the platform's per-user lookup (Slack `users.info` with `include_locale`, through a contract, [i18n.md](i18n.md)), else the instance's first language, and the private replies of that click follow it.

**Features ask the policy through `LanguagePolicy`** (`contracts/languages.py`), resolved from the service registry ([dependency-injection.md](dependency-injection.md)). `shared_languages` takes the conversation (system, tenant and id, [workplace-systems.md](workplace-systems.md) rule 4), so a per-tenant or per-conversation rule changes the host policy and no caller.

**A message in several languages is one value, laid out by the platform.** Features hand `MultilingualText` (ordered language and text pairs) to the platform; `plain_text()` (a line per language, in order) is the layout every platform can show. Slack posts one message, top to bottom; a Teams adapter lays it out as one card with a text block per language; email marks each part's language ([WCAG 3.1.2](https://www.w3.org/WAI/WCAG22/Understanding/language-of-parts)).

**A label carries every language when it fits; a label too long for its platform's cap shows the first language.** A label carries every language in order, joined by " / ", whenever the joined form fits the platform's cap for that label: a calendar event title or an email subject (no cap, `MeetingRequest.label`, laid out by the calendar adapter), a Slack button (75 characters: the incident card's "Statut / Status", "Détails / Details"). Where the joined form does not fit (a Slack modal title, 24 characters), the view shows the first language of its set and the body carries every language. The cap is judged against the joined label, never against the platform alone, and one joiner serves every platform. A label that reads the same in every language ("Google Meet") appears once: both languages are served, and the Federal Identity Program asks equal prominence, not repetition. This keeps both official languages visible with equal prominence where the platform allows it ([Federal Identity Program design standard](https://www.canada.ca/en/treasury-board-secretariat/services/government-communications/federal-identity-program/manual.html)).

**Only the bot's own wording is multilingual.** Text the bot forwards (a webhook sender's alert, a captured message) or that a model writes keeps its source language and appears once, beside the bot's lines ([W3C language tags](https://www.w3.org/International/articles/language-tags/)); AI-written text follows its own feature's rule. **Organisation content that words a shared message as the bot** (a webhook sender kind's title, summary and link labels) holds one template per supported language, required by the kind's file model and its JSON Schema, the content counterpart of the catalogue parity gate ([i18n.md](i18n.md), [organisation-content.md](organisation-content.md)): every configured language is always present, with no runtime fallback. The sender's own text stays one template, in its source language.

## Consequences

- An organisation changes its order or drops a language with a one-line configuration change; this one's production order is its own decision, recorded in `app/config/production.toml`.
- A user whose platform language has no catalogue reads the instance's first language instead of a raw key.
- Cost: a third language needs catalogues and the supported set (a product change), and the parity check grows with it ([i18n.md](i18n.md)).

## Checks

- grep: no tuple or list of language tags in `app/features/` or `app/server/` outside `server/languages/settings.py`. A content file model that requires one template per supported language (`capabilities/webhooks/schemas.py`) names them as its fields, and a test pins them to the supported set.
- `make check-settings-key-ownership`: `[languages]` is in `app/config/base.toml` and owned by `server/languages/settings.py`.
- Review: a new post to a shared conversation passes `MultilingualText` built from `shared_languages`.

## Migration

Tickets: TASK-145.13 (`IncidentConversation.post` takes `MultilingualText` only), TASK-118 (the supported-language lists in `integrations/slack` move with the translator).

Tolerated until then:
- `IncidentConversation.post` accepts a plain string;
- `integrations/slack/users.py` and `provider.py` keep their own supported-language lists, and the provider maps a command's Slack locale outside them to `en-US` before the policy sees it, so a `fr-CA` user is answered in English (TASK-118 passes the raw locale through).

**Changes:**
- 2026-11-25: Accepted. Instance languages configured; shared messages in the instance order, direct interactions in the user's language of choice; `LanguagePolicy` and `MultilingualText` (TASK-193; TASK-145.8.9 OQ2, human D1-D6).
- 2026-11-26: `/sre incident status update`'s notice, the roles announcement and `/sre incident close`'s notices moved to the instance languages, their replies onto `reply_languages`; the tolerated line removed (TASK-145.8.9).
- 2026-11-26: organisation content that words a shared message as the bot holds one template per supported language, required by the kind's file model and its JSON Schema; the sender's text stays in its source language, once (TASK-37.2.1, human).
- 2026-11-25: a label a platform caps shows the first language, an uncapped label carries every language joined by " / " (TASK-145.10.3 plan D8, human approval).
- 2026-12-16: the cap is judged against the joined label: a label whose " / "-joined form fits its platform's cap carries every language (Slack buttons, so the stale notice's " | " buttons move to " / "), one that does not shows the first language; resolves the conflict between the button example and the bilingual buttons already in production (TASK-208.1, TASK-145.9.2.4; Federal Identity Program double-sided format, human approval 2026-12-15).
- 2026-12-16: a label that reads the same in every language appears once (TASK-208.2; no Government of Canada rule asks identical text repeated, human approval).
- 2026-12-16: a view opened from a block action takes the user's language from the platform's per-user lookup, else the instance's first language; the shared-message rule for payloads that name no language covers posts, not views (TASK-208.4, human approval).
