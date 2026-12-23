"""RevenueCat REST API errors."""

from __future__ import annotations


REVENUECAT_KEY_REJECTED_DETAIL = (
    "RevenueCat rejected the API key, or the key lacks a permission. Check it in the "
    "app's RevenueCat settings."
)
REVENUECAT_KEY_UNREADABLE_DETAIL = (
    "The saved RevenueCat key cannot be read. Add a new key in the app's RevenueCat settings."
)
REVENUECAT_UNREACHABLE_DETAIL = "RevenueCat did not answer. Try again in a few minutes."
_KEY_REJECTED_STATUSES = (401, 403)


class RevenueCatAPIError(Exception):
    """Raised when the RevenueCat REST API returns a non-2xx response.

    ``str()`` is the text for users; ``message`` is RevenueCat's own and belongs in logs.
    """

    def __init__(self, status_code: int, body: dict | str):
        self.status_code = status_code
        self.body = body
        if isinstance(body, dict):
            self.message = (
                body.get("message")
                or body.get("error")
                or body.get("title")
                or str(body)[:200]
            )
        else:
            self.message = str(body)[:200]
        super().__init__(self._user_text())

    def _user_text(self) -> str:
        if self.status_code in _KEY_REJECTED_STATUSES:
            return REVENUECAT_KEY_REJECTED_DETAIL
        if isinstance(self.body, dict) and self.body.get("message"):
            return f"RevenueCat: {self.message}"
        return f"RevenueCat answered with error {self.status_code}."


class RevenueCatResponseError(RevenueCatAPIError):
    """Raised when RevenueCat sends no answer, or one that cannot be read."""

    UNREACHABLE_STATUS = 504

    def __init__(self, detail: str, status_code: int = 502):
        super().__init__(status_code, detail)

    def _user_text(self) -> str:
        if self.status_code == self.UNREACHABLE_STATUS:
            return REVENUECAT_UNREACHABLE_DETAIL
        return f"RevenueCat sent an answer that cannot be used: {self.message}."


class RevenueCatRateLimitError(RevenueCatAPIError):
    """Raised when RevenueCat returns 429 after all retries are exhausted."""

    def __init__(self, body: dict | str, retry_after: float):
        super().__init__(429, body)
        self.retry_after = retry_after


class RevenueCatKeyUnreadableError(RevenueCatAPIError):
    """Raised when the stored key cannot be decrypted (changed FERNET_KEY) or cannot be sent."""

    def __init__(self) -> None:
        super().__init__(502, REVENUECAT_KEY_UNREADABLE_DETAIL)

    def _user_text(self) -> str:
        return self.message
