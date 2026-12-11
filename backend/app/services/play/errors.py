"""Exceptions for the Google Play Developer APIs, mirroring ``services/asc/errors.py``."""

from __future__ import annotations

from typing import Any

PLAY_KEY_REJECTED_DETAIL = (
    "Google rejected the service account key. Upload a new JSON key."
)
PLAY_UNREACHABLE_DETAIL = "Google Play could not be reached. Try again shortly."
PLAY_REVIEW_IN_PROGRESS_DETAIL = (
    "A review is in progress in Play Console; wait for it to finish or use hold."
)
UNAUTHORIZED = 401
FORBIDDEN = 403


class PlayKeyInvalidError(Exception):
    """The uploaded file is not a usable service-account key. The message is user-facing."""


class PlayAPIError(Exception):
    """Error answer from a Google API."""

    def __init__(self, status_code: int, body: Any):
        self.status_code = status_code
        error = body.get("error") if isinstance(body, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        self.message = message or f"Google Play API error {status_code}"
        super().__init__(self.message)


class PlayNetworkError(PlayAPIError):
    """No HTTP answer from Google. The message is fixed text; the cause stays in logs."""

    STATUS = 504

    def __init__(self, cause: Exception):
        super().__init__(self.STATUS, {"error": {"message": PLAY_UNREACHABLE_DETAIL}})
        self.cause = cause


class PlayReviewInProgressError(PlayAPIError):
    """Google refused a commit because changes are already in review.

    423, not 409: a 409 means the listing changed and the user should reload,
    which would throw away edits that only need to be held.
    """

    STATUS = 423

    def __init__(self) -> None:
        super().__init__(
            self.STATUS, {"error": {"message": PLAY_REVIEW_IN_PROGRESS_DETAIL}}
        )


class PlayRequestInvalidError(Exception):
    """A local guard refused the request before Google was called. The message is user-facing."""


class PlayListingConflictError(Exception):
    """Live listing text changed since the caller loaded it."""

    def __init__(self, languages: list[str]):
        self.languages = languages
        super().__init__(
            "The live listing changed since it was loaded, or the language already "
            f"exists: {', '.join(languages)}. Reload and apply your edits again."
        )


def play_error_detail(exc: PlayAPIError) -> str:
    """User-facing text for a Google failure, shared by REST, MCP and services."""
    if exc.status_code == UNAUTHORIZED:
        return PLAY_KEY_REJECTED_DETAIL
    if exc.status_code == FORBIDDEN:
        # Google's text names the API to enable or the missing permission.
        return f"Google Play refused access: {exc.message}"
    return exc.message
