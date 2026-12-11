"""IAM authentication tokens for an ElastiCache serverless cache, as a valkey-py credential provider.

A token is a SigV4-presigned ``connect`` request for the cache's user, signed with
the task's ambient AWS credentials (decisions/service-accounts.md: no stored key
where the vendor accepts workload identity). It follows the AWS example in
"Authenticating with IAM" (ElastiCache user guide). A token lives 15 minutes and
is reused for 10, which also keeps new connections under ElastiCache's IAM
authentication rate.
"""

import threading
import time
from collections.abc import Callable
from urllib.parse import urlencode, urlunsplit

import botocore.session
from botocore.credentials import Credentials, ReadOnlyCredentials
from botocore.hooks import HierarchicalEmitter
from botocore.model import ServiceId
from botocore.signers import RequestSigner
from valkey.credentials import CredentialProvider

TOKEN_LIFETIME_SECONDS = 900
TOKEN_REUSE_SECONDS = 600


class ElastiCacheIamCredentialProvider(CredentialProvider):
    """Returns (user, token) for one ElastiCache user on one serverless cache."""

    def __init__(
        self,
        *,
        user_id: str,
        cache_name: str,
        region: str,
        credentials: Callable[[], Credentials | ReadOnlyCredentials],
    ) -> None:
        self._user_id = user_id
        self._cache_name = cache_name
        self._region = region
        self._credentials = credentials
        self._lock = threading.Lock()
        self._token = ""
        self._signed_at = 0.0
        # The signer holds its event emitter by weak reference, so the provider keeps it alive.
        self._events = HierarchicalEmitter()

    def get_credentials(self) -> tuple[str, str]:
        """Return the user and a token signed less than ten minutes ago."""
        with self._lock:
            now = time.time()
            if not self._token or now - self._signed_at >= TOKEN_REUSE_SECONDS:
                self._token = self._sign()
                self._signed_at = now
            return self._user_id, self._token

    def _sign(self) -> str:
        query = urlencode({"Action": "connect", "User": self._user_id, "ResourceType": "ServerlessCache"})
        url = urlunsplit(("https", self._cache_name, "/", query, ""))
        signer = RequestSigner(ServiceId("elasticache"), self._region, "elasticache", "v4", self._credentials(), self._events)
        signed = signer.generate_presigned_url(
            {"method": "GET", "url": url, "body": {}, "headers": {}, "context": {}},
            operation_name="connect",
            expires_in=TOKEN_LIFETIME_SECONDS,
            region_name=self._region,
        )
        return str(signed).removeprefix("https://")


def ambient_credential_provider(*, user_id: str, cache_name: str) -> ElastiCacheIamCredentialProvider:
    """Build the provider on the SDK's default credential chain and region (the task role on ECS)."""
    session = botocore.session.get_session()
    region = session.get_config_variable("region")
    if not region:
        raise RuntimeError("no AWS region configured for signing ElastiCache IAM tokens (AWS_DEFAULT_REGION)")

    def credentials() -> Credentials | ReadOnlyCredentials:
        found = session.get_credentials()
        if found is None:
            raise RuntimeError("no AWS credentials found for signing ElastiCache IAM tokens")
        # Refreshable credentials renew themselves when read near expiry.
        return found.get_frozen_credentials()

    return ElastiCacheIamCredentialProvider(user_id=user_id, cache_name=cache_name, region=region, credentials=credentials)
