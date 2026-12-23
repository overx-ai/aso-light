"""How long the API clients wait after a 429."""

from __future__ import annotations

import math

import httpx

MAX_RATE_LIMIT_WAIT_SECONDS = 60.0


def retry_after_seconds(response: httpx.Response, default: float) -> float:
    # The header may also hold an HTTP date; the caller's own delay stands in for it.
    try:
        seconds = float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return default
    return seconds if math.isfinite(seconds) and seconds >= 0 else default


def rate_limited_detail(seconds: float) -> str:
    return f"Too many requests. Try again in about {math.ceil(seconds / 60)} minutes."
