"""IAM authentication tokens for the ElastiCache serverless cache.

The provider is given fixed AWS credentials and a region, and time is frozen, so
each token is a deterministic SigV4 presigned URL. The tests parse it and assert
what ElastiCache checks: the connect action for the configured user on a
serverless cache, the cache name as the host, the elasticache service in the
signing scope, and a 900-second life. A token is reused for ten minutes, then a
new one is signed. The credentials returned to the client are (user, token), with
no scheme on the token. The ambient provider is also built on botocore's own session,
with credentials and region from the environment and no config file, so the
object the SDK chain returns reaches the signer as it does on a task.
"""

from urllib.parse import parse_qs, urlsplit

import pytest
from botocore.credentials import Credentials
from freezegun import freeze_time

from infrastructure.rate_limit.aws_iam import ElastiCacheIamCredentialProvider, ambient_credential_provider

pytestmark = pytest.mark.unit

USER_ID = "sre-bot-rate-limit"
CACHE_NAME = "sre-bot-rate-limit"
REGION = "ca-central-1"
CREDENTIALS = Credentials("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "session-token")


def _provider() -> ElastiCacheIamCredentialProvider:
    return ElastiCacheIamCredentialProvider(
        user_id=USER_ID, cache_name=CACHE_NAME, region=REGION, credentials=lambda: CREDENTIALS
    )


def _query(token: str) -> dict[str, str]:
    parsed = urlsplit(f"https://{token}")
    assert parsed.hostname == CACHE_NAME
    assert parsed.path == "/"
    return {name: values[0] for name, values in parse_qs(parsed.query).items()}


@freeze_time("2026-12-11 15:00:00")
def test_token_is_a_presigned_connect_request_for_the_serverless_cache_and_user():
    user, token = _provider().get_credentials()

    query = _query(token)
    assert user == USER_ID
    assert not token.startswith("https://")
    assert query["Action"] == "connect"
    assert query["User"] == USER_ID
    assert query["ResourceType"] == "ServerlessCache"
    assert query["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256"
    assert query["X-Amz-Expires"] == "900"
    assert query["X-Amz-Date"] == "20261211T150000Z"
    assert query["X-Amz-Credential"] == f"AKIDEXAMPLE/20261211/{REGION}/elasticache/aws4_request"
    assert query["X-Amz-Security-Token"] == "session-token"
    assert query["X-Amz-Signature"]


def test_token_is_reused_for_ten_minutes_then_signed_again():
    provider = _provider()
    with freeze_time("2026-12-11 15:00:00") as frozen:
        first = provider.get_credentials()
        frozen.tick(599)
        reused = provider.get_credentials()
        frozen.tick(1)
        renewed = provider.get_credentials()

    assert reused == first
    assert renewed != first
    assert _query(renewed[1])["X-Amz-Date"] == "20261211T151000Z"


@freeze_time("2026-12-11 15:00:00")
def test_the_ambient_provider_signs_with_the_sdk_chain_credentials_and_region(monkeypatch: pytest.MonkeyPatch, tmp_path):
    for name, value in {
        "AWS_ACCESS_KEY_ID": "AKIDAMBIENT",
        "AWS_SECRET_ACCESS_KEY": "ambient-secret",
        "AWS_SESSION_TOKEN": "ambient-session",
        "AWS_DEFAULT_REGION": REGION,
        "AWS_CONFIG_FILE": str(tmp_path / "config"),
        "AWS_SHARED_CREDENTIALS_FILE": str(tmp_path / "credentials"),
        "AWS_EC2_METADATA_DISABLED": "true",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    user, token = ambient_credential_provider(user_id=USER_ID, cache_name=CACHE_NAME).get_credentials()

    query = _query(token)
    assert user == USER_ID
    assert query["X-Amz-Credential"] == f"AKIDAMBIENT/20261211/{REGION}/elasticache/aws4_request"
    assert query["X-Amz-Security-Token"] == "ambient-session"
