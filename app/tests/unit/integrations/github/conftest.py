"""Isolation fixtures and a throwaway GitHub App key for GitHub integration unit tests.

``_github_env_isolation`` (autouse) removes every GITHUB_* and GITHUB__* variable, disables the
.env file and clears the cached provider, so a test observes only the files it installs and the
variables it sets. ``install_github_files`` writes a base and a local file into tmp_path and
installs them. ``private_key_pem`` and ``public_key_pem`` are one fresh RSA key pair; nothing is
ever signed against GitHub with it.
"""

import os
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from contracts.configuration import install_configuration_files
from integrations.github.settings import GitHubSettings, get_github_settings
from server.configuration.loader import TomlConfigurationFiles

API_URL = "https://github.example.test/api/v3"
APP_ID = 123456
ORGANIZATIONS = ("cds-snc", "cds-snc-sandbox")
TENANT = f'[github.tenant]\napp_id = {APP_ID}\norganizations = ["cds-snc", "cds-snc-sandbox"]\napi_url = "{API_URL}"\n'


@cache
def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def private_key_pem() -> str:
    return (
        _key()
        .private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        .decode("ascii")
    )


def public_key_pem() -> str:
    return (
        _key()
        .public_key()
        .public_bytes(encoding=serialization.Encoding.PEM, format=serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode("ascii")
    )


@pytest.fixture(autouse=True)
def _github_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Apply env + cache isolation for every GitHub unit test."""
    monkeypatch.setitem(GitHubSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.startswith("GITHUB_"):
            monkeypatch.delenv(key, raising=False)
    get_github_settings.cache_clear()
    yield
    get_github_settings.cache_clear()


def install_github_files(tmp_path: Path, base: str = "[github]\n", environment: str = "") -> None:
    (tmp_path / "base.toml").write_text(base, encoding="utf-8")
    (tmp_path / "local.toml").write_text(environment, encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )
