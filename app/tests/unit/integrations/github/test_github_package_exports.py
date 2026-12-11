"""The GitHub vendor package exports only its client factory, its classifier and its settings.

Read from the package's ``__all__``: organisation operations (membership checks, blocking users)
live with their consumers, never in ``integrations.github``.
"""

import pytest

from integrations import github

pytestmark = pytest.mark.unit


def test_the_package_exports_the_factory_the_classifier_and_the_settings() -> None:
    assert sorted(github.__all__) == [
        "GitHubSettings",
        "GitHubTenant",
        "build_github_client",
        "classify_github_error",
        "get_github_settings",
    ]
