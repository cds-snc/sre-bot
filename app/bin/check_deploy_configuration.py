#!/usr/bin/env python3
"""Deploy configuration check: one environment's files boot the configuration phase and satisfy every enabled plugin.

decisions/plugins.md "CI proves the declarations": a deployment's configuration file is validated
before it ships, by this check and never by a test (decisions/testing.md: no test reads a
deployment's file). For the named environment it:

  1. removes every ``<TABLE>__`` variable from its own process and works from an empty directory,
     so no shell variable and no ``.env`` file reaches a slice;
  2. sets a placeholder for each environment-only name the environment's secret source supplies:
     ``ssm`` supplies the names ``terraform/ssm.tf`` creates, ``codespaces`` the names whose
     declared source is a Codespaces secret (``bin.generate_env_example.collect``);
  3. runs the host configuration phase on the files (``load_host_configuration``): every slice it
     builds validates, with its cross-slice rules;
  4. loads the enabled plugins on the host's plugin manager (this process's only one), fires only ``register_requirements`` and
     reports each declaration that does not resolve against the configured systems and the built
     slices, and each required environment-only secret its source does not supply.

The check sees no value held in SSM or in Codespaces; boot fail-fast and the deployment circuit
breaker cover a wrong value. It asserts no value of the files: any organisation runs it on its own.

Usage:
    python -m bin.check_deploy_configuration --environment production --supplied-by ssm
    python -m bin.check_deploy_configuration --environment local --supplied-by codespaces
    [--config-dir DIR] [--ssm-tf FILE]
"""

import argparse
import json
import os
import re
import sys
import tempfile
import tomllib
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

import structlog
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError

from bin.audit_env_coverage import SSM_TF, terraform_parameters
from bin.generate_env_example import EnvName, collect
from contracts.configuration import ConfigurationError, ConfigurationSlice
from contracts.plugins.requirements import Requirement
from server.configuration.host_configuration import load_host_configuration
from server.configuration.loader import CONFIG_DIR
from server.configured_systems import read_configured_systems
from server.plugins.manager import get_plugin_manager, load_plugins
from server.plugins.requirements import declared_requirements, unmet_requirements
from server.plugins.settings import get_plugins_settings

SUPPLIERS = ("ssm", "codespaces")
# A slice reads only <TABLE>__ names (decisions/configuration.md), so these are every slice's variables.
SLICE_VARIABLE = re.compile(r"^[A-Z][A-Z0-9_]*__[A-Z0-9_]+")
PLACEHOLDER = "placeholder-value"
_PLACEHOLDER_EMAIL = "deploy-check@deploy-check.iam.gserviceaccount.com"


@cache
def _placeholder_service_account_key() -> str:
    """A fresh RSA key in the downloaded JSON shape, so the Google slice's key check parses it."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    return json.dumps(
        {
            "type": "service_account",
            "project_id": "deploy-check",
            "private_key_id": "0" * 16,
            "private_key": pem,
            "client_email": _PLACEHOLDER_EMAIL,
            "client_id": "0" * 21,
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    )


def placeholder(name: str) -> str:
    """The value set for a supplied name: shaped where the slice checks the shape at boot, opaque otherwise."""
    shaped = {
        "GOOGLE_WORKSPACE__TENANT__SERVICE_ACCOUNT_EMAIL": _PLACEHOLDER_EMAIL,
        "GOOGLE_WORKSPACE__TENANT__FEDERATION_AUDIENCE": (
            "//iam.googleapis.com/projects/0/locations/global/workloadIdentityPools/deploy-check/providers/deploy-check"
        ),
        "AWS__TENANT__INSTANCE_ID": "d-" + "0" * 10,
        "AWS__TENANT__INSTANCE_ARN": "arn:aws:sso:::instance/ssoins-" + "0" * 16,
        "PEOPLE__EMAIL_KEY_SECRET": "deploy-check-" + "0" * 32,
    }
    if name == "GOOGLE_WORKSPACE__TENANT__SERVICE_ACCOUNT_KEY":
        return _placeholder_service_account_key()
    return shaped.get(name, PLACEHOLDER)


def _merged_files(config_dir: Path, environment: str) -> dict[str, Any]:
    """The top-level tables of base.toml and ``<environment>.toml``, the environment file's last."""
    merged: dict[str, Any] = {}
    for name in ("base.toml", f"{environment}.toml"):
        path = config_dir / name
        if path.is_file():
            for table, body in tomllib.loads(path.read_text(encoding="utf-8")).items():
                merged[table] = {**merged.get(table, {}), **body} if isinstance(body, dict) else body
    return merged


def _slices_with_a_tenant_entry() -> set[str]:
    """The tables whose slice has a ``tenant`` entry: a slice-level credential there needs the entry."""
    pending: list[type[ConfigurationSlice]] = list(ConfigurationSlice.__subclasses__())
    tables: set[str] = set()
    while pending:
        candidate = pending.pop()
        pending.extend(candidate.__subclasses__())
        header = candidate.model_config.get("toml_table_header", ())
        if "tenant" in candidate.model_fields and len(header) == 1:
            tables.add(header[0])
    return tables


def unconfigured_vendor_credential(name: str, files: Mapping[str, Any], tenant_tables: set[str]) -> bool:
    """Whether the name is a slice-level credential of a vendor the files leave without a tenant entry."""
    if "__" not in name or "__TENANT__" in name:
        return False
    table = name.split("__")[0].lower()
    body = files.get(table, {})
    return table in tenant_tables and not (isinstance(body, dict) and body.get("tenant"))


def supplied_names(source: str, entries: Iterable[EnvName], files: Mapping[str, Any], ssm_tf: Path = SSM_TF) -> set[str]:
    """The environment-only names the secret source supplies.

    The task definition injects every SSM parameter terraform creates. A developer holds a
    Codespaces secret only where it is wanted: a vendor credential whose tenant entry the
    environment's files leave out would fail boot, so Codespaces does not supply it
    (bin.audit_env_coverage reports such a secret for deletion).
    """
    if source == "ssm":
        return {entry.name for entry in entries} & terraform_parameters(ssm_tf)
    tenant_tables = _slices_with_a_tenant_entry()
    return {
        entry.name
        for entry in entries
        if entry.source == "codespaces" and not unconfigured_vendor_credential(entry.name, files, tenant_tables)
    }


def isolate_environment(environment: str, supplied: Iterable[str]) -> None:
    """Leave only ENVIRONMENT, the platform names and a placeholder per supplied name in this process."""
    for name in [name for name in os.environ if SLICE_VARIABLE.match(name)]:
        del os.environ[name]
    for name in supplied:
        os.environ[name] = placeholder(name)
    os.environ["ENVIRONMENT"] = environment


def unsupplied_names(declared: Mapping[str, tuple[Requirement, ...]], known: set[str], supplied: set[str]) -> list[str]:
    """Each required environment-only secret its source does not supply."""
    problems: list[str] = []
    for plugin, requirements in declared.items():
        for requirement in requirements:
            name = requirement.setting.upper().replace(".", "__")
            if name in known and name not in supplied:
                problems.append(
                    f"{plugin} requires {requirement.setting}, an environment-only secret ({name}) no source supplies"
                )
    return problems


def configuration_problems(config_dir: Path, known: set[str], supplied: set[str]) -> list[str]:
    """Run the configuration phase and the plugin requirement resolution; return what fails."""
    try:
        load_host_configuration(config_dir)
    except (ConfigurationError, ValidationError) as error:
        return [f"the configuration phase fails: {error}"]

    logger = structlog.get_logger()
    pm = get_plugin_manager()
    load_plugins(pm, get_plugins_settings().disabled(), logger)
    declared = declared_requirements(pm, logger)

    problems = unsupplied_names(declared, known, supplied)
    try:
        failures = unmet_requirements(declared, read_configured_systems())
    except (ConfigurationError, ValueError) as error:
        return [*problems, f"settings do not validate: {error}"]
    return [*problems, *(f"{failure.plugin} requires {failure.setting}, which does not resolve" for failure in failures)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--supplied-by", required=True, choices=SUPPLIERS)
    parser.add_argument("--config-dir", type=Path, default=CONFIG_DIR)
    parser.add_argument("--ssm-tf", type=Path, default=SSM_TF)
    args = parser.parse_args(argv)

    config_dir = args.config_dir.resolve()
    entries, _ = collect()
    supplied = supplied_names(args.supplied_by, entries, _merged_files(config_dir, args.environment), args.ssm_tf)
    isolate_environment(args.environment, supplied)
    with tempfile.TemporaryDirectory() as workdir:
        os.chdir(workdir)
        problems = configuration_problems(config_dir, {entry.name for entry in entries}, supplied)

    label = f"{args.environment} ({args.supplied_by})"
    if problems:
        print(f"deploy configuration check failed for {label}:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(f"deploy configuration check passed for {label}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
