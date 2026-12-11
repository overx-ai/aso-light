"""Async client for the Google Play Developer APIs."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

import httpx
import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.fernet import InvalidToken
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from app.core.security import decrypt_value
from app.services.play.errors import (
    UNAUTHORIZED,
    PlayAPIError,
    PlayKeyInvalidError,
    PlayNetworkError,
)

if TYPE_CHECKING:
    from app.models.play import PlayCredential

logger = logging.getLogger(__name__)

# Never the ``token_uri`` from the uploaded key: that would let an upload point
# our server at any host.
GOOGLE_TOKEN_URL: Final = "https://oauth2.googleapis.com/token"
REPORTING_API_URL: Final = "https://playdeveloperreporting.googleapis.com/v1beta1"
PUBLISHER_API_URL: Final = "https://androidpublisher.googleapis.com/androidpublisher/v3"
PUBLISHER_UPLOAD_URL: Final = "https://androidpublisher.googleapis.com/upload/androidpublisher/v3"
SCOPES: Final = (
    "https://www.googleapis.com/auth/androidpublisher",
    "https://www.googleapis.com/auth/playdeveloperreporting",
)
JWT_BEARER_GRANT: Final = "urn:ietf:params:oauth:grant-type:jwt-bearer"
SERVICE_ACCOUNT_TYPE: Final = "service_account"
MAX_IDENTIFIER_LENGTH: Final = 255

_TOKEN_LIFETIME_SECONDS = 3600
_TOKEN_REFRESH_MARGIN_SECONDS = 60
_TIMEOUT_SECONDS = 60.0
_MAX_ATTEMPTS = 5
_BACKOFF_BASE_SECONDS = 1.0
_MAX_BACKOFF_SECONDS = 30.0

KEY_UNREADABLE_DETAIL: Final = (
    "The stored Google key cannot be read. Upload the JSON key again."
)


@dataclass(frozen=True)
class ServiceAccountKey:
    client_email: str
    private_key_id: str
    private_key: str = field(repr=False)


def _is_rsa_private_key(pem: str) -> bool:
    try:
        return isinstance(
            load_pem_private_key(pem.encode(), password=None), RSAPrivateKey,
        )
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return False


def _is_identifier(value: str) -> bool:
    return len(value) <= MAX_IDENTIFIER_LENGTH and value.isascii() and value.isprintable()


def parse_service_account_key(content: bytes) -> ServiceAccountKey:
    """Validate an uploaded key file. Raises :class:`PlayKeyInvalidError`."""
    try:
        data = json.loads(content)
    except (ValueError, RecursionError) as exc:
        raise PlayKeyInvalidError("The key file is not valid JSON.") from exc
    if not isinstance(data, dict) or data.get("type") != SERVICE_ACCOUNT_TYPE:
        raise PlayKeyInvalidError(
            "This is not a service account key. Create a JSON key for a service "
            "account in Google Cloud Console."
        )
    fields = [data.get(f) for f in ("client_email", "private_key_id", "private_key")]
    if not all(isinstance(value, str) and value for value in fields):
        raise PlayKeyInvalidError("The key file is missing required fields.")
    key = ServiceAccountKey(*fields)
    if not (_is_identifier(key.client_email) and _is_identifier(key.private_key_id)):
        raise PlayKeyInvalidError("The key file has an invalid client_email or private_key_id.")
    if not _is_rsa_private_key(key.private_key):
        raise PlayKeyInvalidError("The private key in the file is corrupt.")
    return key


def _retry_delay(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After", "")
    delay = (
        float(retry_after) if retry_after.isdigit()
        else _BACKOFF_BASE_SECONDS * 2**attempt
    )
    return min(delay, _MAX_BACKOFF_SECONDS)


class PlayClient:
    """Authenticated access for one service account. Use as ``async with``."""

    def __init__(self, key: ServiceAccountKey):
        self._key = key
        self._client = httpx.AsyncClient(timeout=_TIMEOUT_SECONDS)
        self._token = ""
        self._token_expires_at = 0.0
        self._token_lock = asyncio.Lock()

    @classmethod
    def from_credential(cls, credential: PlayCredential) -> PlayClient:
        """The only place a stored Google key is decrypted."""
        try:
            private_key = decrypt_value(credential.private_key_encrypted)
        except InvalidToken as exc:
            raise PlayKeyInvalidError(KEY_UNREADABLE_DETAIL) from exc
        if not _is_rsa_private_key(private_key):
            raise PlayKeyInvalidError(KEY_UNREADABLE_DETAIL)
        return cls(ServiceAccountKey(
            credential.client_email, credential.private_key_id, private_key,
        ))

    async def __aenter__(self) -> PlayClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """One call, retried on 429 and, for reads only, on 5xx."""
        for attempt in range(_MAX_ATTEMPTS):
            try:
                response = await self._client.request(method, url, **kwargs)
            except httpx.RequestError as exc:
                logger.warning("Google Play request failed: %s %s: %r", method, url, exc)
                raise PlayNetworkError(exc) from exc
            retryable = response.status_code == httpx.codes.TOO_MANY_REQUESTS or (
                method == "GET" and response.is_server_error
            )
            if not retryable or attempt == _MAX_ATTEMPTS - 1:
                break
            await asyncio.sleep(_retry_delay(response, attempt))
        return response

    async def _access_token(self) -> str:
        async with self._token_lock:
            now = time.time()
            if now < self._token_expires_at:
                return self._token
            assertion = jwt.encode(
                {
                    "iss": self._key.client_email,
                    "scope": " ".join(SCOPES),
                    "aud": GOOGLE_TOKEN_URL,
                    "iat": int(now),
                    "exp": int(now) + _TOKEN_LIFETIME_SECONDS,
                },
                self._key.private_key,
                algorithm="RS256",
                headers={"kid": self._key.private_key_id},
            )
            response = await self._send(
                "POST", GOOGLE_TOKEN_URL,
                data={"grant_type": JWT_BEARER_GRANT, "assertion": assertion},
            )
            if response.is_client_error and response.status_code != httpx.codes.TOO_MANY_REQUESTS:
                # A revoked or deleted key comes back as 400 invalid_grant.
                logger.warning("Google refused a service account token: %s", response.status_code)
                raise PlayAPIError(UNAUTHORIZED, {})
            body = self._json(response)
            token, lifetime = body.get("access_token"), body.get("expires_in")
            if not isinstance(token, str) or not isinstance(lifetime, int):
                raise PlayAPIError(httpx.codes.BAD_GATEWAY, None)
            self._token = token
            self._token_expires_at = now + lifetime - _TOKEN_REFRESH_MARGIN_SECONDS
            return self._token

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json() if response.content else {}
        except ValueError:
            body = None
        if not response.is_success:
            raise PlayAPIError(response.status_code, body)
        if not isinstance(body, dict):
            raise PlayAPIError(httpx.codes.BAD_GATEWAY, None)
        return body

    async def request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        token = await self._access_token()
        response = await self._send(
            method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs,
        )
        return self._json(response)

    async def upload(self, url: str, content: bytes, content_type: str) -> dict[str, Any]:
        token = await self._access_token()
        response = await self._send(
            "POST",
            url,
            params={"uploadType": "media"},
            content=content,
            headers={"Authorization": f"Bearer {token}", "Content-Type": content_type},
        )
        return self._json(response)

    async def get_all_pages(
        self, url: str, items_key: str, params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        query = dict(params or {})
        while True:
            page = await self.request("GET", url, params=query)
            page_items = page.get(items_key, [])
            if not isinstance(page_items, list):
                raise PlayAPIError(httpx.codes.BAD_GATEWAY, None)
            items.extend(page_items)
            next_token = page.get("nextPageToken")
            if not next_token:
                return items
            query["pageToken"] = next_token
