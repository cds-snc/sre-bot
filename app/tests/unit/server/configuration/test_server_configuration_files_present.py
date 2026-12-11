"""Unit tests for the checked-in configuration files in app/config.

The ENVIRONMENT values come from HostInfo's Literal annotation, so a file named
for no environment fails here. Each development file is loaded through the real
loader, which parses it and applies the table and key-case checks; the
deployment's file is checked by make check-deploy-configuration.
"""

from typing import get_args

import pytest

from contracts.configuration import HostInfo
from server.configuration import CONFIG_DIR, load_configuration_files

pytestmark = pytest.mark.unit

ENVIRONMENTS = get_args(HostInfo.__annotations__["environment"])


def test_environment_literal_lists_the_three_environments() -> None:
    """Guards the parametrisation below against an annotation that no longer yields the values."""
    assert set(ENVIRONMENTS) == {"local", "ci", "production"}


# The repository's own environments; a deployment's file (production) is validated by
# make check-deploy-configuration, never by a test.
DEVELOPMENT_ENVIRONMENTS = ("local", "ci")


@pytest.mark.parametrize("environment", DEVELOPMENT_ENVIRONMENTS)
def test_every_development_environment_has_a_file_that_loads_with_the_base_file(environment: str) -> None:
    """base.toml and <environment>.toml exist and pass the loader's checks."""
    files = load_configuration_files(environment)

    assert files.paths == (CONFIG_DIR / "base.toml", CONFIG_DIR / f"{environment}.toml")


def test_no_file_without_an_environment() -> None:
    """Every file in app/config is the base file or one ENVIRONMENT value's file; the development files are all there."""
    names = {path.name for path in CONFIG_DIR.glob("*.toml")}

    assert names <= {"base.toml", *(f"{environment}.toml" for environment in ENVIRONMENTS)}
    assert {"base.toml", *(f"{environment}.toml" for environment in DEVELOPMENT_ENVIRONMENTS)} <= names
