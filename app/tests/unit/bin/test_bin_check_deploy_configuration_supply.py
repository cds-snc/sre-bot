"""Which environment-only names each secret source supplies to the deploy configuration check.

The rules run on hand-built entries, a terraform file written to tmp_path and in-memory file
tables, so no configuration file or terraform of the repository is read. The placeholders are
checked against the patterns the slices validate at boot.
"""

import json
import re
from pathlib import Path

import pytest

from bin.check_deploy_configuration import placeholder, supplied_names, unconfigured_vendor_credential
from bin.generate_env_example import EnvName
from integrations.aws.settings import AwsTenant

pytestmark = pytest.mark.unit


def _entry(name: str, source: str) -> EnvName:
    return EnvName(name=name, module="tests", source=source, description="")


ENTRIES = [
    _entry("SLACK__BOT_TOKEN", "codespaces"),
    _entry("NOTIFY__SRE_USER_NAME", "codespaces"),
    _entry("INCIDENT_RESPONSE__HANDBOOK_ID", "codespaces"),
    _entry("GEO__LOCAL_ONLY", "local"),
]
TENANT_FILES = {"slack": {"tenant": {"team_id": "T0"}}, "notify": {"timeout_seconds": 60.0}}


def test_the_parameter_store_supplies_the_names_terraform_creates(tmp_path: Path) -> None:
    ssm_tf = tmp_path / "ssm.tf"
    ssm_tf.write_text('sre_bot_secret_names = toset(["SLACK__BOT_TOKEN", "NOTIFY__SRE_USER_NAME", "UNDECLARED"])\n')

    assert supplied_names("ssm", ENTRIES, TENANT_FILES, ssm_tf) == {"SLACK__BOT_TOKEN", "NOTIFY__SRE_USER_NAME"}


def test_codespaces_supplies_its_names_except_a_credential_of_an_unconfigured_vendor() -> None:
    assert supplied_names("codespaces", ENTRIES, TENANT_FILES) == {"SLACK__BOT_TOKEN", "INCIDENT_RESPONSE__HANDBOOK_ID"}


@pytest.mark.parametrize(
    ("name", "files", "expected"),
    [
        ("NOTIFY__SRE_USER_NAME", {}, True),
        ("NOTIFY__SRE_USER_NAME", {"notify": {"tenant": {"api_url": "https://notify.example.test"}}}, False),
        ("NOTIFY__TENANT__API_URL", {}, False),
        ("INCIDENT_RESPONSE__HANDBOOK_ID", {}, False),
        ("ENVIRONMENT", {}, False),
    ],
)
def test_only_a_slice_level_credential_of_a_vendor_without_its_entry_is_unconfigured(
    name: str, files: dict, expected: bool
) -> None:
    assert unconfigured_vendor_credential(name, files, {"notify", "slack"}) is expected


def test_the_aws_tenant_placeholders_match_the_patterns_the_slice_validates() -> None:
    tenant = AwsTenant(instance_id=placeholder("AWS__TENANT__INSTANCE_ID"), instance_arn=placeholder("AWS__TENANT__INSTANCE_ARN"))

    assert tenant.instance_id.startswith("d-")


def test_the_google_key_placeholder_is_a_parseable_service_account_key() -> None:
    info = json.loads(placeholder("GOOGLE_WORKSPACE__TENANT__SERVICE_ACCOUNT_KEY"))

    assert info["type"] == "service_account"
    assert info["client_email"] == placeholder("GOOGLE_WORKSPACE__TENANT__SERVICE_ACCOUNT_EMAIL")
    assert re.match(r"-----BEGIN PRIVATE KEY-----", info["private_key"])


def test_an_unshaped_name_gets_the_opaque_placeholder() -> None:
    assert placeholder("SLACK__BOT_TOKEN") == "placeholder-value"
