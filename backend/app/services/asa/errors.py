"""Errors raised from the Apple Search Ads service layer."""
from __future__ import annotations

import httpx

TOKEN_REQUEST_FAILED = "token request failed"


class ASAAPIError(Exception):
    """An error from the Apple Search Ads API.

    Carries `status` (HTTP status, when available) and a truncated `body`
    excerpt for diagnostics. Service code should map this to ToolError /
    HTTPException at the API boundary; never expose the raw body to LLM
    clients or end users.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        body: str | None = None,
    ) -> None:
        self.message = message
        self.status = status
        self.body = body
        super().__init__(message)

    def __str__(self) -> str:
        body_preview = (self.body or "")[:500]
        if self.status is not None:
            return f"ASA API {self.status}: {self.message} ({body_preview})"
        return f"ASA API: {self.message} ({body_preview})"


class ProductPageNotFoundError(Exception):
    """The campaign's app has no Custom Product Page with this id."""


ASA_KEY_REJECTED_DETAIL = "Apple Ads rejected the key. Add a new one in Settings."
ASA_UNREACHABLE_DETAIL = "Apple Ads did not answer. Try again in a few minutes."
_KEY_REJECTED_STATUSES = (401, 403)


def asa_error_detail(exc: Exception) -> str:
    """User-facing text; the exception itself names paths and ids."""
    if isinstance(exc, httpx.HTTPError) or (isinstance(exc, ASAAPIError) and exc.status is None):
        return ASA_UNREACHABLE_DETAIL
    if not isinstance(exc, ASAAPIError):
        return "Unexpected error; the server log has the details."
    # The token endpoint answers 400 to a key it does not know.
    if exc.status in _KEY_REJECTED_STATUSES or (exc.message == TOKEN_REQUEST_FAILED and exc.status == 400):
        return ASA_KEY_REJECTED_DETAIL
    if exc.status == 429:
        return "Apple Ads: Too many requests. Try again later."
    return f"Apple Ads answered with error {exc.status}."
