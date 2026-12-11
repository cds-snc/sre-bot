---
id: TASK-217.2
title: >-
  Access lines and legacy_api_endpoint_accessed log the /hook route, never the
  URL token
status: Done
assignee: []
created_date: '2026-12-11T18:18:00Z'
updated_date: '2026-12-11T20:29:00Z'
labels:
  - webhooks
  - security
  - logging
dependencies: []
parent_task_id: TASK-217
priority: high
ordinal: 597000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0c.2. uvicorn's access line and api/router.py's legacy_api_endpoint_accessed write the request path, which for /hook/{webhook_id} and /api/v1/hook/{webhook_id} holds the legacy credential. A uvicorn.access filter (beside LivenessAccessFilter, decisions/health-checks.md pattern) and the legacy-call logger rewrite a path under a configured prefix to the prefix plus {webhook_id}, keeping the mount (TASK-37.4.3's access-log check reads which mount callers use) and dropping any query string's values. Prefixes are a [logging] setting, redacted_path_prefixes, default /hook/ and /api/v1/hook/. Covers the dark pipeline route too, which serves the same paths. Production; one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A uvicorn access line for /hook/<token> and /api/v1/hook/<token> renders the path as /hook/{webhook_id} and /api/v1/hook/{webhook_id}; other paths and the liveness classification are unchanged (tests)
- [x] #2 A query string on a redacted path keeps its keys and drops its values, as OpenTelemetry url.query (test)
- [x] #3 security.md's identity rule drops 'by new code': no code logs the URL token or a value derived from it (review)
- [x] #4 legacy_api_endpoint_accessed logs the matched route template and the query keys, never the path or query values (test)
- [x] #5 [logging] redacted_route_templates is a typed setting (each a path prefix then one final {name} placeholder) defaulting to /hook/{webhook_id} and /api/v1/hook/{webhook_id}; an environment override replaces it (test with kwargs)
- [x] #6 observability.md states that a request path holding a credential is logged as its route template, with sources (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 approved 2026-12-11 (human); refined 2026-12-11 against the code (no scope change except the legacy line, below).
Facts checked: uvicorn 0.55 (h11; httptools not installed) logs '%s - "%s %s HTTP/%s" %d' with args (client, method, raw_path + '?' + query_string, http_version, status); raw_path is the path as sent (percent-encoding kept). configure_logging(environment, logging_settings) already calls _route_uvicorn_through_root(), and the bootstrap pipeline builds LoggingSettings.model_construct(), so the code default applies before [logging] loads. FastAPI sets scope['route'] before router dependencies run: log_legacy_calls sees route.path_format '/hook/{webhook_id}' on the bare mount (the only mount the legacy dependency covers).
Steps (TDD):
1. LoggingSettings.redacted_path_prefixes: tuple[str, ...] = ('/hook/', '/api/v1/hook/'); base.toml [logging] gains the key; env LOGGING__REDACTED_PATH_PREFIXES (JSON array). A validator requires each prefix to start and end with '/'.
2. infrastructure/logging/paths.py: redact_path(path_with_query, prefixes) -> str: matched on the path with runs of '/' collapsed (so a sender's '//hook/<t>' 404 is covered); a match returns the prefix + '{webhook_id}' and, when a query string is present, '?' + its keys with empty values (OpenTelemetry url.query: keep keys, drop values); no match returns the input unchanged.
3. infrastructure/logging/filters.py RedactedPathAccessFilter(prefixes): rewrites record.args[2] when args is the 5-tuple; never drops a record; installed on uvicorn.access before LivenessAccessFilter in _route_uvicorn_through_root(prefixes) (idempotent, replaced on a reconfigure so the loaded slice wins over the bootstrap default).
4. api/router.py log_legacy_calls: logs route (scope['route'].path_format, 'unmatched' when absent) instead of path, and query_keys (sorted keys) instead of query_params. Refinement over the approved plan: the route template needs no setting and is exact (OpenTelemetry http.route); the legacy geolocate line gets the same treatment (its path carries the looked-up address).
5. Remove the TODO(TASK-217.2) exclusion in tests/integration/legacy_surface/test_webhook_route_log_lines_surface.py: the token sweep then covers legacy_api_endpoint_accessed.
6. observability.md: rule 'a request path or query value holding a credential is logged as its route template; query keys stay, values go' with sources (OpenTelemetry http.route, url.path/url.query scrubbing; ASVS 8.3.1; CWE-598; CWE-532), Checks line, Changes entry; security.md:38 drops 'by new code'.
Tests: unit redact_path (prefixes by kwargs; query keys; collapsed slashes; percent-encoded token; non-matching path unchanged); unit filter (5-tuple rewritten, other shapes untouched, liveness classification unchanged after it); pipeline test (tests/unit/infrastructure/logging): an access record for /hook/<t>?k=v renders '/hook/{webhook_id}?k=' through the production processors; legacy-call line test (route and query_keys, no token); settings test with kwargs (no deployment file). Gates as CLAUDE.md. Production; log content only; one revert. No change notice (team-only logs; saved Logs Insights queries on the access line's path now match the template).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 source check: ASVS 4.0 8.3.1 covers query parameters (CWE-319 in the ASVS table), not URLs in general; observability.md cites it for the query half and CWE-598's reasoning (a URL is logged by every hop) for the path.

2026-12-11 implemented, TDD (new tests failed first at import: paths module and filter missing; the settings validator tests failed until '/{id}' was refused). infrastructure/logging/paths.py: ROUTE_TEMPLATE (a prefix of at least one segment, then one final {name}), template_prefix, redact_path (collapsed slashes, query keys kept with empty values). filters.py RedactedPathAccessFilter rewrites args[2] of the 5-tuple access record, never drops; setup.py installs it first on uvicorn.access and replaces it on each configure_logging, so the loaded slice wins over the bootstrap defaults. LoggingSettings.redacted_route_templates (default /hook/{webhook_id}, /api/v1/hook/{webhook_id}; validator), base.toml key. Refinement over the plan: route templates instead of bare prefixes, so each route carries its own placeholder and the logging code holds no webhook name; AC reworded through the CLI (a mistaken removal of the observability AC was restored as AC #6). api/router.py log_legacy_calls logs route (FastAPI's scope route path_format) and sorted query_keys. The TODO(TASK-217.2) exclusion is gone: the token sweep covers legacy_api_endpoint_accessed. ADRs: observability.md rule, Checks line, Changes entry; security.md identity rule says 'nor logged', the WAF log named as TASK-217.3's, Changes entry. Tests: test_logging_paths_redact.py, test_logging_filters_redacted_path_access.py, test_settings.py class, test_setup.py (webhook access line renders the template; templates replaced on reconfigure; the JSON-rendering pin moved to a /geolocate path), test_webhook_route_log_lines_surface.py legacy-line test. Gates (cd app, flock, sequential): ruff and format clean; lint-imports 20 kept; check_settings_key_ownership, check_package_shape, check_test_seams, check_task_references OK; check_deploy_configuration production (ssm) and local (codespaces) passed; mypy Found 28 errors in 8 files (baseline); pytest 10497 passed, 8 skipped. The worktree venv was re-synced from the lock after the switch (#1986's cloud_accounts entry point). No change notice: team-only logs; saved Logs Insights queries matching a /hook path in the access line now see the template.

2026-12-11 Copilot review on #1994 (2 threads, both real): (1) legacy_api_endpoint_accessed still logged the raw Referer, which can hold /hook/<token>: it now logs referer_origin (scheme and host, userinfo dropped) via _referer_origin in api/router.py; test_webhook_route_legacy_call_line_logs_the_referrer_origin_only. (2) the redacted_route_templates validator echoed the malformed values, bypassing describe_validation_error's no-value rule: it now names positions only; test_a_malformed_template_error_names_its_position_never_its_value. ruff, format, targeted tests (514 passed), mypy on the changed files clean; no terraform query reads the referer field.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
uvicorn's access line logs /hook/{webhook_id} and /api/v1/hook/{webhook_id} (route templates from [logging] redacted_route_templates, collapsed slashes, query keys kept and values dropped); legacy_api_endpoint_accessed logs FastAPI's matched route and query keys; observability.md rule with sources; security.md says no code logs the URL token. The WAF log follows in TASK-217.3.
<!-- SECTION:FINAL_SUMMARY:END -->
