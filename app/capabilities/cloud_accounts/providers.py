"""Singleton provider of the cloud accounts capability: the configured directory or the unavailable one."""

from functools import lru_cache

import structlog

from capabilities.cloud_accounts.adapters.aws_organizations import (
    build_aws_organizations_accounts,
    organisations_role,
)
from capabilities.cloud_accounts.adapters.unconfigured import UnconfiguredCloudAccounts
from capabilities.cloud_accounts.api import CloudAccounts
from capabilities.cloud_accounts.settings import get_cloud_accounts_settings

logger = structlog.get_logger()


@lru_cache(maxsize=1)
def get_cloud_accounts_singleton() -> CloudAccounts:
    """Build the source once: AWS Organizations when an organisations role is set, else unavailable."""
    role = organisations_role()
    if not role:
        logger.info("cloud_accounts_unconfigured")
        return UnconfiguredCloudAccounts()
    settings = get_cloud_accounts_settings()
    return build_aws_organizations_accounts(role, max_groups=settings.max_groups, max_accounts=settings.max_accounts)
