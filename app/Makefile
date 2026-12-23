.PHONY: dev dev-setup fmt install lint test test-unit test-integration test-legacy test-all fmt-ci lint-ci install-dev run test-coverage-unit backlog-board audit-client-usage-matrix client-usage-matrix check-sdk-typing check-vendor-package-contract check-runtime-imports check-aws-platform-seam check-import-contracts check-fake-coverage check-settings-key-ownership check-package-shape check-test-seams check-deploy-configuration check-task-references check-exactly-once check-content-schemas export-content-schemas new-package env-example debug install-ci lint-types lock-check test-coverage-integration test-coverage-all test-coverage test-new test-generated-weekly

dev:
	ENVIRONMENT=local uv run uvicorn --factory main:create_app --reload

dev-setup: # Requires to be signed in to AWS
	uv sync
	sh ../.devcontainer/maxmind-create.sh
	sh ../.devcontainer/dynamodb-create.sh

debug:
	ENVIRONMENT=local LOGGING__LOG_LEVEL=DEBUG uv run uvicorn --factory main:create_app --reload

fmt:
	uv run ruff check --fix . $(ARGS)
	uv run ruff format . $(ARGS)

install:
	uv sync --no-dev

install-dev:
	uv sync

lint:
	uv run ruff check .

lint-types:
	@command -v uv >/dev/null 2>&1 && uv run mypy . --check-untyped-defs --explicit-package-bases || echo "⚠️  uv not installed. Run 'make install-dev' to enable type checking."

# Test runs skip coverage so they stay fast in sessions and CI; use test-coverage for a report.
PYTEST_ARGS = --show-capture=log --log-level=INFO -r fE
LEGACY_TEST_PATHS = tests/api tests/modules tests/integrations tests/utils tests/test_factory_validation.py

# NEW STRUCTURE: Pure unit tests
test-unit:
	uv run pytest tests/unit $(PYTEST_ARGS)

# NEW STRUCTURE: Integration tests
test-integration:
	uv run pytest tests/integration $(PYTEST_ARGS)

# NEW STRUCTURE: Both unit and integration (recommended going forward)
test-new:
	uv run pytest tests/unit tests/integration $(PYTEST_ARGS)

# LEGACY: All legacy tests (gradual phase-out)
test-legacy:
	uv run pytest $(LEGACY_TEST_PATHS) $(PYTEST_ARGS)

# RUN ALL: New + legacy (default, maintain backward compatibility; CI runs this)
test: test-new test-legacy

# The generated tests, randomized with the weekly budget (decisions/testing.md Generated tests).
test-generated-weekly:
	uv run pytest tests -m generated --hypothesis-profile=fuzz-weekly $(PYTEST_ARGS)

# Opt-in coverage: the same suites as test, each with its coverage report
test-coverage:
	uv run coverage run -m pytest tests/unit tests/integration $(PYTEST_ARGS) && \
	uv run coverage report -m
	uv run coverage run -m pytest $(LEGACY_TEST_PATHS) $(PYTEST_ARGS) && \
	uv run coverage report -m

# ALL tests including smoke, load, performance (explicit opt-in for slower tests)
test-all:
	uv run coverage run -m pytest tests --show-capture=log --log-level=INFO -r fE && \
	uv run coverage report -m

# Coverage reports with focus on new structure
lock-check:
	uv lock --check

install-ci: lock-check
	uv sync --locked

test-coverage-unit:
	uv run coverage run -m pytest tests/unit --cov=modules --cov=api --show-capture=log --log-level=INFO -r fE && \
	uv run coverage report -m && \
	uv run coverage html

test-coverage-integration:
	uv run coverage run -m pytest tests/integration --cov=modules --cov=integrations --show-capture=log --log-level=INFO -r fE && \
	uv run coverage report -m && \
	uv run coverage html

test-coverage-all:
	uv run coverage run -m pytest tests/unit tests/integration --cov --cov-report=html --show-capture=log --log-level=INFO -r fE && \
	uv run coverage report -m

lint-ci:
	uv run ruff check .
	@command -v uv >/dev/null 2>&1 && uv run mypy . --check-untyped-defs || true

fmt-ci:
	uv run ruff format --check .

audit-client-usage-matrix:
	bash bin/generate_client_usage_matrix.sh

client-usage-matrix: audit-client-usage-matrix

check-sdk-typing:
	uv run python -m bin.check_sdk_typing

check-vendor-package-contract:
	uv run python -m bin.check_vendor_package_contract

check-runtime-imports:
	uv run python -m bin.check_runtime_imports

check-aws-platform-seam:
	uv run python -m bin.check_aws_platform_seam

check-import-contracts:
	uv run lint-imports

check-fake-coverage:
	uv run python -m bin.check_fake_coverage

check-settings-key-ownership:
	uv run python -m bin.check_settings_key_ownership

check-package-shape:
	uv run python -m bin.check_package_shape

check-test-seams:
	uv run python -m bin.check_test_seams

check-deploy-configuration: # The deployment's and the development environment's files pass the configuration phase and satisfy every enabled plugin
	uv run python -m bin.check_deploy_configuration --environment production --supplied-by ssm
	uv run python -m bin.check_deploy_configuration --environment local --supplied-by codespaces

check-task-references:
	uv run python -m bin.check_task_references

check-exactly-once: # Fail on a claim of exactly-once delivery in app/ or decisions/ (decisions/reliability.md)
	uv run python -m bin.check_exactly_once

check-content-schemas: # Fail when a content kind's checked-in schema drifts or any content file fails its kind or Backstage's own schemas
	uv run python -m bin.check_content_schemas
	uv run python -m bin.check_backstage_entities

export-content-schemas: # Regenerate the checked-in content schemas; pass DIR=path to also export them elsewhere
	uv run python -m bin.check_content_schemas --write $(if $(DIR),--export $(DIR))

new-package: # Create a feature, capability, umbrella, subdomain, core or common package; asks for each value, or pass ARGS="feature <name> --area <area>"
	uv run python -m bin.new_package $(ARGS)

env-example: # Regenerate app/.env.example from the settings classes
	uv run python -m bin.generate_env_example

backlog-board: # Backlog.md web UI (Kanban board) at http://localhost:6421
	cd .. && backlog browser --no-open --port 6421

run:
	uv run uvicorn --factory main:create_app
