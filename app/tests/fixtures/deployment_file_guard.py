"""Refuse, for the whole test session, any open of a deploying organisation's configuration file.

A test holds for any organisation's files (decisions/testing.md, decisions/cloud-portability.md),
so no test reads the deployment's environment file: not directly, not through the loader, not
through a copy of the configuration directory and not by booting with ENVIRONMENT=production. A
test checks a configuration rule through the slice's keyword arguments, a file it writes to
tmp_path, or the repository's own development files (base, ci, local). The deployment's file is
validated by ``make check-deploy-configuration`` instead.

The guard is a runtime audit hook (PEP 578) on the ``open`` event, so it also catches a read made
by application code a test drives. An audit hook cannot be removed: it is installed once per
session, from the root conftest.
"""

import os
import sys
from pathlib import Path
from typing import Any

DEPLOYMENT_FILE_NAMES = frozenset({"production.toml"})


class DeploymentConfigurationReadError(PermissionError):
    """A test opened a deploying organisation's configuration file."""


def protected_paths(config_dir: Path) -> frozenset[str]:
    """The resolved paths of the deployment files under the application's configuration directory."""
    return frozenset(os.path.realpath(config_dir / name) for name in DEPLOYMENT_FILE_NAMES)


def install_deployment_file_guard(config_dir: Path) -> None:
    """Install the audit hook that refuses an open of a deployment file under ``config_dir``."""
    protected = protected_paths(config_dir)

    def _refuse_deployment_file(event: str, args: tuple[Any, ...]) -> None:
        if event != "open" or not args or not isinstance(args[0], str | bytes | os.PathLike):
            return
        path = os.fsdecode(args[0])
        if os.path.basename(path) not in DEPLOYMENT_FILE_NAMES:
            return
        if os.path.realpath(path) in protected:
            raise DeploymentConfigurationReadError(
                f"a test opened {path}: tests read no deployment's configuration file; write the file to "
                "tmp_path or use base, ci or local (decisions/testing.md)"
            )

    sys.addaudithook(_refuse_deployment_file)
