"""Unit tests for the cloud accounts capability's [cloud_accounts] slice.

The slice's table and defaults are read from its class configuration and field metadata; a bound
below one, given to the constructor as the configuration path does, is refused as a configuration error naming the key, because a zero
bound would fail every read.
"""

from typing import Any

import pytest

from capabilities.cloud_accounts.settings import CloudAccountsSettings
from contracts.configuration import ConfigurationError, ConfigurationSlice

pytestmark = pytest.mark.unit


def _zero(field: str) -> dict[str, Any]:
    return {field: 0}


def test_the_slice_reads_the_cloud_accounts_table() -> None:
    config = CloudAccountsSettings.model_config

    assert issubclass(CloudAccountsSettings, ConfigurationSlice)
    assert (config.get("toml_table_header"), config.get("env_prefix")) == (("cloud_accounts",), "CLOUD_ACCOUNTS__")


def test_the_read_bounds_have_defaults() -> None:
    fields = CloudAccountsSettings.model_fields

    assert (fields["max_groups"].default, fields["max_accounts"].default) == (200, 1000)


@pytest.mark.parametrize("field", ["max_groups", "max_accounts"])
def test_a_bound_below_one_is_refused(field: str) -> None:
    with pytest.raises(ConfigurationError):
        CloudAccountsSettings(**_zero(field))
