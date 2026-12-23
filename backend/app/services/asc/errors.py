"""Custom exceptions for App Store Connect API interactions."""

REPLACE_ASC_KEY_HINT = (
    "Add a new key under Credentials and sync apps before you delete the old one."
)
ASC_KEY_REJECTED_DETAIL = f"App Store Connect rejected the API key. {REPLACE_ASC_KEY_HINT}"
ASC_UNREACHABLE_DETAIL = "App Store Connect could not be reached. Try again shortly."
ASC_ANSWER_UNREADABLE_DETAIL = "App Store Connect sent an unreadable answer. Try again shortly."
ASC_WRITE_UNCONFIRMED_DETAIL = (
    "App Store Connect sent an unreadable answer, so this change is not confirmed. "
    "Check it in App Store Connect before you repeat it."
)
_ASC_AUTH_STATUSES = frozenset({401, 403})


class CredentialDecryptError(Exception):
    """The stored .p8 cannot be decrypted or is not a valid PEM private key.

    Distinct from a transport / API error: indicates the data at rest is
    corrupt or was encrypted with a different key. Callers should map this
    to a 400-class response telling the user to replace the key.
    """


class AppsSyncError(Exception):
    """Every key failed. The message names them with their reasons and is for users."""


class ASCRequestInvalidError(Exception):
    """The request is malformed before it ever reaches Apple.

    A distinct type rather than a bare ``ValueError`` on purpose: the service
    methods that raise it also parse JSON, and ``json.JSONDecodeError`` *is* a
    ``ValueError``. A caller catching ``ValueError`` around them would turn a
    malformed upstream body into a confident 400 whose detail is a raw Python
    message — which CLAUDE.md forbids.

    REST maps this to 400; MCP maps it to ``ToolError``.
    """


class IAPScheduleUnsyncedError(Exception):
    """Applying prices to an IAP that has prices on one side only.

    Apple replaces the ENTIRE ``iapPriceSchedule`` on every apply. An empty
    ``IAPPrice`` cache while Apple holds manual prices means the user chose
    the new prices without having seen the current ones. Stored prices while
    Apple reports none mean a sync has to settle which is true.

    REST maps this to 409; MCP maps it to ``ToolError``.
    """


class SubscriptionPricesUnsyncedError(Exception):
    """Applying a price where Apple holds one that is not stored locally.

    Without the current price the safety band, ``preserveCurrentPrice`` and
    the start date would all be chosen as if the territory had no price.

    REST maps this to 409; MCP maps it to ``ToolError``.
    """


class ReviewAnsweredError(Exception):
    """Posting to a review that has a reply, which Apple would overwrite.

    REST maps this to 409; MCP maps it to ``ToolError``.
    """

    def __init__(self, response_id: str, text: str):
        self.response_id = response_id
        self.text = text
        super().__init__("This review already has a reply, so nothing was posted.")


class ChildResourceNotFoundError(Exception):
    """A child resource id does not belong to its verified parent.

    Raised by the membership-assertion helpers in
    :mod:`app.services.asc.pricing` when a caller passes a
    localization / intro-offer id that is not a child of the parent
    (subscription / IAP / group) they authorized against, and by
    :mod:`app.services.reviews.ownership` when a caller passes a
    review_id / response_id that a DB-backed map has not recorded as
    belonging to the app they authorized against (ASC exposes no reverse
    "which app owns this review" lookup, so reviews can't use the same
    live re-list-and-check approach the pricing helpers use). Either way
    this is the IDOR guard: the parent is owned by the caller, but the
    child must also be proven to belong to that parent before any
    read/mutate/delete.

    REST maps this to 404; MCP maps it to ``ToolError``.
    """


class ASCAPIError(Exception):
    """Error returned from the App Store Connect API."""

    def __init__(self, status_code: int, response_body: dict):
        self.status_code = status_code
        self.response_body = response_body
        errors = response_body.get("errors", [])
        messages = [
            e.get("detail", e.get("title", "Unknown error")) for e in errors
        ]
        self.message = "; ".join(messages) or f"ASC API error {status_code}"
        super().__init__(self.message)


class ASCRateLimitError(ASCAPIError):
    """Rate limit (429) from App Store Connect API."""

    def __init__(self, response_body: dict, retry_after: float | None = None):
        self.retry_after = retry_after
        super().__init__(429, response_body)


class ASCNetworkError(ASCAPIError):
    """No HTTP answer from App Store Connect: a connect failure or timeout.

    The message is fixed text, never the cause: many callers forward
    ``exc.message`` to users, and the cause names hosts and Python types.
    """

    STATUS = 504

    def __init__(self, cause: Exception):
        super().__init__(self.STATUS, {"errors": [{"detail": ASC_UNREACHABLE_DETAIL}]})
        self.cause = cause


class ASCAnswerUnreadableError(ASCAPIError):
    """A success status whose body is not what was asked for. A write may be live: never re-send it."""

    STATUS = 502

    def __init__(self, method: str, detail: str | None = None):
        if detail is None:
            detail = ASC_ANSWER_UNREADABLE_DETAIL if method == "GET" else ASC_WRITE_UNCONFIRMED_DETAIL
        super().__init__(self.STATUS, {"errors": [{"detail": detail}]})


def asc_error_detail(exc: ASCAPIError) -> str:
    """User-facing text for an Apple failure, shared by REST, MCP and services."""
    if isinstance(exc, ASCNetworkError):
        return ASC_UNREACHABLE_DETAIL
    if exc.status_code in _ASC_AUTH_STATUSES:
        return ASC_KEY_REJECTED_DETAIL
    return exc.message


def is_outage(exc: ASCAPIError, *, create: bool = False) -> bool:
    """Whether the next request will likely fail too, after all its retries.

    ``create`` is for a failed POST: the client never retries one that got a 5xx,
    so that answer says little about the next.
    """
    if isinstance(exc, ASCAnswerUnreadableError):
        return False
    if create and exc.status_code >= 500 and not isinstance(exc, ASCNetworkError):
        return False
    return exc.status_code == 429 or exc.status_code >= 500
