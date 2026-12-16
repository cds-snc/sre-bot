---
id: TASK-225
title: Socket Mode connection resets no longer log at error level
status: Done
assignee: []
created_date: '2026-12-16T20:28:00Z'
updated_date: '2026-12-16T20:29:00Z'
labels:
  - logging
  - slack
dependencies: []
priority: high
ordinal: 627000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slack Socket Mode drops its websocket with ConnectionResetError ([Errno 104] Connection reset by peer) and reconnects by itself, but slack_sdk logs the drop at ERROR, so each reset raises the SREBotErrorLogged metric and the 'SRE Bot Errors' alarm in production. downgrade_transient_socket_mode_errors already rewrites broken pipes and non-certificate SSL errors from the slack_sdk.socket_mode logger to info; connection resets join that set.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A slack_sdk.socket_mode ERROR naming ConnectionResetError or '[Errno 104] Connection reset by peer' renders at info with error_type ConnectionResetError and socket_mode_transient true
- [x] #2 Other Socket Mode errors (auth failures, connection refused, certificate verification) keep their error level
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Failing cases in test_formatters.py for the four slack_sdk message shapes that carry a reset (on_error, check state, OSError while receiving, Error code 104), and the reset case in the end-to-end test_setup.py render test.
2. Add the ConnectionResetError pattern to _TRANSIENT_SOCKET_ERROR_PATTERNS in infrastructure/logging/formatters.py; update its comment and docstring.
3. No Terraform change: the SREBotErrorLogged skip regex already excludes level info lines.
Verification: ruff, the logging unit tests, mypy on infrastructure/logging.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Verified: cd app && uv run ruff check . (All checks passed); uv run pytest tests/unit/infrastructure/logging (155 passed, 4 new formatter cases red before the pattern); uv run mypy infrastructure/logging (no issues). slack_sdk 'Error code: 104' and 'Got an OSError while receiving data' lines carry only str(e), so the pattern also matches the errno text. The provider passes logging.getLogger('slack_sdk.socket_mode') to SocketModeHandler, so the logger prefix check covers them.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Slack Socket Mode connection resets (ConnectionResetError, [Errno 104] Connection reset by peer) from the slack_sdk.socket_mode logger now render at info with error_type ConnectionResetError and socket_mode_transient true, so the self-healing reconnects no longer raise SREBotErrorLogged or the SRE Bot Errors alarm. Other Socket Mode errors keep the error level.
<!-- SECTION:FINAL_SUMMARY:END -->
