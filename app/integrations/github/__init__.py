"""GitHub vendor package: the client factory, its error classifier and the settings slice."""

from .client import build_github_client, classify_github_error
from .settings import GitHubSettings, GitHubTenant, get_github_settings

__all__ = [
    "GitHubSettings",
    "GitHubTenant",
    "build_github_client",
    "classify_github_error",
    "get_github_settings",
]
