---
id: TASK-199
title: >-
  Offered severity levels as configuration: pickers and the API derive from the
  domain set
status: Done
assignee:
  - '@me'
created_date: '2026-11-27T18:25:00Z'
updated_date: '2026-11-30T19:15:00Z'
labels:
  - incident
  - configuration
dependencies:
  - TASK-145.7.10
priority: low
ordinal: 552000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The severity scale is a closed domain set in features/incident/common/vocabulary.py (levels 0 to 4 or unset, decisions/incident-management.md vocabulary): stored records depend on it, so it stays code. Which of those levels a declare or update offers is organisation policy (teams use different scales until the organisation standardises), so it becomes a typed setting per decisions/configuration.md (plain constants are avoided). Raised 2026-11-27 by the human at the TASK-145.7.10 cutover, where the pickers were made to derive from Severity (SEVERITY_OPTIONS in features/incident/response/entrypoints/slack_show_views.py). Single PR from main after 18.L9b merges.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 [incident_core] offered_severities, an ordered list of levels with a base.toml default of [0, 1, 2, 3, 4]; boot fails naming the key on an empty list, a duplicate or a value outside Severity
- [x] #2 The Slack declare form and the update modal offer unset plus exactly the configured levels in order, read at call time; a stored severity outside the configured list still shows in show and preselects nothing in the update modal
- [x] #3 decisions/incident-management.md vocabulary names the setting: the closed set is the domain's, the offered subset is configuration; every channel (Slack, a future Teams adapter, the HTTP API input check) derives from them
- [x] #4 ruff, mypy (no new errors in touched files), make check-settings-key-ownership, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Planned in full 2026-11-30 against main 91ccc343. Status: APPROVED 2026-11-30 (human, as recommended: OQ1 accept with the S7 rule, OQ2 settled, both scope changes). Single PR from main on task-199-offered-severities.

## Goal
The closed set stays Severity 0-4 (features/incident/common/vocabulary.py:29). Which levels a declare or update offers becomes [incident_core] offered_severities, default [0, 1, 2, 3, 4]. With the default nothing changes for anyone.

## Size gate
One sentence, one subsystem (features/incident). Production code files: common/settings.py, config/base.toml, response/providers.py, response/entrypoints/{slack_show_views,slack_show,slack_declare_views,slack_declare}.py = 7 files, about 50 changed LOC; plus 2 READMEs and 1 ADR line. Passes: no decomposition, one revert restores today.

## Call sites found (rg over app/, tests excluded)
- SEVERITY_OPTIONS: defined slack_show_views.py:52; read at :182 (_select) and slack_declare_views.py:17, :109.
- build_field_view: slack_show.py:187 only. build_declare_view: slack_declare.py:184 (locale toggle), :331 (_open_form) only.
- Severity parsing of a submission: slack_show.py:295 (_changes), slack_declare.py:389 (_severity).
- Show rendering: slack_show_views.py:107 uses severity_value(incident.severity), not the options, so a stored unoffered level already shows. _select :190 already preselects nothing for a value outside the options.
- The slice is built in the configuration phase: server/configuration/host_configuration.py:251, so a validator error fails boot.
- No incident HTTP API route exists; AC #3's API half is an ADR rule until one is built.
- Legacy modules/incident severity lists are deleted by #1901 and unregistered since #1900: not touched.

## Steps
S1 common/settings.py: offered_severities: tuple[Annotated[Severity, BeforeValidator(<whole number only>)], ...] = Field(default=tuple(Severity), description=...). The element check accepts an int or a Severity and nothing else: verified that a bool, "1" and 1.0 are refused, 5 is refused by the enum. One field_validator refuses empty and duplicate, shaped as server/languages/settings.py `shared`. Order kept as written. Docstrings list the key. (cloud-portability.md Persisted enum values: strict where chosen.)
S2 config/base.toml: offered_severities = [0, 1, 2, 3, 4] in [incident_core] after dev_conversation_names, with a comment. No environment file sets it; ci.toml gets no [incident_core] table.
S3 response/providers.py: offered_severities() -> tuple[Severity, ...] returning get_incident_core_settings().offered_severities, read per call. Placed between placement_schedule_lookup and oncall_lookup, away from Stack L2's hunks.
S4 slack_show_views.py: SEVERITY_OPTIONS deleted; severity_options(offered: Sequence[Severity]) -> tuple[str, ...] returns none then severity_value of each level. build_field_view and _select take a required keyword offered_severities.
S5 slack_declare_views.py: build_declare_view takes a required keyword offered_severities and uses severity_options. Module docstring updated.
S6 slack_show.py:187, slack_declare.py:184, :331 pass providers.offered_severities() at the call.
S7 decisions/incident-management.md: vocabulary line, after "it narrows only if the organisation standardises": the closed set is the domain's; the levels offered for a new choice are [incident_core] offered_severities, an ordered, non-empty subset, and every channel derives from it. The level is checked against the list in force when the choice is offered: a chat form when it is opened or re-rendered (its submission may carry any domain level it was offered), an HTTP request when it arrives (a new choice outside the list is refused; a replay of a stored declare and a change that leaves the severity alone are not checked). A stored level outside the list stays valid, is shown and is never rewritten; narrowing the list migrates no record. One dated Changes line.
S8 READMEs: features/incident/response/README.md:67 and features/incident/README.md:17.

## AC traceability
AC1 -> S1, S2 -> test_incident_common_settings_load.py
AC2 -> S3-S6 -> test_incident_response_show_views.py, _declare_views.py, _show_entrypoint.py, _declare_entrypoint.py
AC3 -> S7, S8 -> review
AC4 -> gates

## Test matrix (failing first)
Happy: default is all levels in order; a configured [1, 2, 3] is offered as none, sev-1, sev-2, sev-3; order [3, 1] kept, in both modals.
Boundary: single level; SEV0 alone (value 0 not read as empty); unset is always first; base.toml and the code default agree.
Failure, each naming offered_severities: empty list, duplicate, 5, -1, true, "1", 1.0, a scalar.
Stored outside the list: show displays sev-4, update modal has no initial_option.
Read at call time: change the slice between two presses, two form opens and a locale toggle; each reflects the current value.
In flight (OQ1): a submission carrying a level no longer offered is written, in declare and update.
Existing: test_incident_response_declare_views.py:25,55 (imports SEVERITY_OPTIONS) and show_views builder calls gain the argument. Legacy surface pins keep every assertion unchanged (default config).

## Assumptions and doubts
- Assumes the configuration merge replaces a list rather than appending it; verify with a test or the loader before S2 is relied on.
- Assumes monkeypatching the slice attribute works in tests as test_incident_response_declare_entrypoint.py:359 does; else substitute providers.offered_severities. make check-test-seams decides.
- Declare and update share one list; no use case wants two.

## Overlap with open PRs (diffed against main)
- #1901: features/incident/README.md only. #1913: base.toml ([incident_response] lines), slack_declare.py:232,266,279, providers.py, response/README.md:10,126, decisions/incident-management.md; none edits slack_show_views.py, slack_declare_views.py, slack_show.py or common/settings.py. #1888: base.toml [incident_postmortem], READMEs.
- Expected textual conflict: the end of the incident-management.md Changes list (#1909, #1912, #1913 append there too): keep both sides. Trial merge in a throwaway clone (pushing disabled) at implementation; whichever merges second rebases.
- This PR does not wait on Stack L2 and Stack L2 does not wait on it.

## Blast radius and rollback
The merge deploys the declare form and update modal builders; wrong code could break opening them, which the pins cover. One git revert restores today; no stored data, SSM, terraform or IAM. A bad value stops boot, so ECS keeps the running revision. No user announcement or change notice with the default; an environment that later narrows the list needs a user announcement then.

## Domain-model evolution
No entity is added or reshaped. Cases walked: an organisation on 1-3 (narrow list, SEV0 and SEV4 records still read and show); a team standardising later (edit the list only); level re-added (no migration); legacy upgrade and rollback view (read the closed set, untouched); reminders by severity (TASK-192: keys must cover the closed set, not the offered list, since stored levels can lie outside it). Per-team lists are rejected: the ADR says each team picks from the offered levels.

## Open questions, assessed at program scope (2026-11-30, human request)
OQ1 An open form carries a level a deploy just removed. ADR: gap. cloud-portability.md (Persisted enum values) covers levels outside the closed set only, and incident-management.md says nothing on when an offered subset is checked. Precedent: forms opened before a deploy are accepted as a short window (TASK-144.4, 144.5, 140.7, 145.7.10 N16), none on a policy subset. Upcoming: TASK-165.2 AC #9 and #11 own the HTTP declare and say nothing on offered levels. Practice: a removed severity stays on existing incidents and leaves the pickers (FireHydrant, https://docs.firehydrant.com/docs/severities-and-priorities); OWASP validates on the server against an allow list (https://owasp.org/www-project-secure-coding-practices-quick-reference-guide/stable-en/02-checklist/05-checklist). The submitted level is still checked on the server against the closed set. Recommendation: accept, with the one rule in S7. Correction: the earlier text said a refusal makes the responder redo the form; the declare form already answers a bad name with an inline error (slack_declare.py), so a refusal is one re-pick, costing about 30 lines and two catalogue keys in files #1912, #1913 and #1914 also edit. Cost of accepting: one record may hold a level outside policy, one click to correct.
OQ2 A boolean in the list. ADR: settled by cloud-portability.md (a closed enum stored through records is strict where chosen, settings named). Precedent: incident_items.py and legacy_rollback.py refuse a bool as a severity. Pydantic lax mode accepts bool for int (https://pydantic.dev/docs/validation/latest/concepts/conversion_table/). Applied in S1, widened to strings and floats; no question left. Found beside it, not changed here: every plain int key has the same lax reading (verified: n = true reads as 1) and configuration.md does not state a rule.

## Scope changes (approved 2026-11-30)
- TASK-165.2: new AC, the HTTP declare refuses a severity outside [incident_core] offered_severities (a replay of a stored declare is not re-checked), with tests and 422 problem details.
- TASK-192: its per-severity settings cover the closed set 0-4, not the offered list, since stored levels can lie outside it.
- configuration.md lax integers: no change proposed (a typo of that kind has not been found in a file; a strict rule would also have to allow the environment's string values).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30, implemented on task-199-offered-severities (plan and scope changes approved by the human the same day).

What changed: [incident_core] offered_severities (default all five levels, base.toml and code agree); boot fails naming the key on empty, duplicate, outside the closed set, or not a whole number (true, "1", 1.0 refused). SEVERITY_OPTIONS deleted; severity_options(offered) feeds both modals; providers.offered_severities() reads the setting at each open, locale toggle and press. A stored level outside the list is shown and preselects nothing. A form already open when the list narrows is accepted. decisions/incident-management.md vocabulary and Changes; two READMEs. Scope changes written: TASK-165.2 AC (HTTP declare), TASK-192 comment.

Gates on base 91ccc343: ruff clean; check-import-contracts 16 kept 0 broken; settings-key-ownership, package-shape, test-seams OK (no net-new); mypy 33 errors in 11 files, none in features/incident common or response (main baseline 33/11); pytest tests --ignore=tests/smoke 8606 passed. Two plan items proved beyond plan: a list in an environment file replaces the base file's list. Rebased onto main df36c1d7 in a throwaway clone: 2956 incident and surface tests pass there.

No user announcement or change notice: the default changes nothing. No human check open.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Offered severities are [incident_core] offered_severities (default 0 to 4); the Slack pickers read it at each render, a stored level outside it stays valid, and the API rule is recorded (TASK-165.2).
<!-- SECTION:FINAL_SUMMARY:END -->
