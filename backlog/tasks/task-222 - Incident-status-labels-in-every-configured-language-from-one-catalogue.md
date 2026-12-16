---
id: TASK-222
title: Incident status labels in every configured language, from one catalogue
status: To Do
assignee: []
created_date: '2026-12-16T15:44:00Z'
updated_date: '2026-12-16T15:44:00Z'
labels:
  - incident
  - features
  - i18n
dependencies:
  - TASK-208
priority: medium
ordinal: 622000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Today every place that shows an incident's status shows its stored English value ('In Progress', 'Ready to be Reviewed'): the help text (the French one too), the status and close notices (TASK-145.8.9), the show modal, the incident card (TASK-208.2) and the incident list. decisions/languages.md makes the bot's own wording multilingual, and a status label is the bot's wording, while the stored value is data. Common practice keeps the stored value stable and language-neutral and maps each enum member to a display label from the catalogue (Django TextChoices labels with gettext_lazy, https://docs.djangoproject.com/en/5.2/ref/models/fields/; W3C, separating localizable elements, https://www.w3.org/International/questions/qa-i18n). Scope: one label per IncidentStatus member (and Severity if its display is not already a code) in en-US and fr-FR, one helper every Slack surface uses, a catalogue test that every member has a label in every supported language; the stored values and the status command's accepted input unchanged (the command may also accept the French labels: decide at planning). Found in TASK-208.2's program-scope review (2026-12-16, human approved creating it). Plan at pickup (/plan-task).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every IncidentStatus member has a label in every supported language, read from the catalogue; a test fails when a member or a language lacks one
- [ ] #2 The help text, the status, field and close notices, the show modal and the incident card show the label in the languages of their audience (shared conversation: every configured language in order; a reply or modal: the user's language)
- [ ] #3 Stored values, the API's status values and the incident list sheet's cells are unchanged (the list is a record export, not a bot message)
- [ ] #4 ruff, the make checks, mypy and the targeted tests pass, output in the notes
<!-- AC:END -->
