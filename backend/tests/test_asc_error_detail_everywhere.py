"""Guard (bug 060): no REST route or MCP tool puts Apple's raw message after ``ASC API error:``.

An Apple failure reaches the user as ``asc_http_exception(exc)`` (REST) or
``asc_error_detail(exc)`` (MCP): a rejected key becomes the "re-upload your
.p8" hint and a network failure fixed text with a 504.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException, status

from app.api.v1.cpp import _asc_502
from app.services.asc.errors import ASC_KEY_REJECTED_DETAIL, ASCAPIError
from tests._async_harness import run_async

APP_ROOT = Path(__file__).resolve().parent.parent / "app"
GUARDED_PACKAGES = ("api", "mcp")
HAND_BUILT_ASC_ERROR = "ASC API error: {exc.message"
MIN_GUARDED_SOURCES = 20


def test_no_route_or_tool_hand_builds_asc_error_text():
    sources = [
        path
        for package in GUARDED_PACKAGES
        for path in sorted((APP_ROOT / package).rglob("*.py"))
    ]
    assert len(sources) > MIN_GUARDED_SOURCES, f"expected the api and mcp trees, got {len(sources)} files"

    offenders = [
        f"{path.relative_to(APP_ROOT.parent)}:{number}"
        for path in sources
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if HAND_BUILT_ASC_ERROR in line
    ]
    assert not offenders, (
        f"use asc_http_exception / asc_error_detail instead of {HAND_BUILT_ASC_ERROR!r}: {offenders}"
    )


def test_an_apple_401_from_a_cpp_route_is_a_502_with_the_key_hint():
    async def reject() -> None:
        async with _asc_502():
            raise ASCAPIError(status.HTTP_401_UNAUTHORIZED, {"errors": [{"detail": "NOT_AUTHORIZED"}]})

    with pytest.raises(HTTPException) as exc_info:
        run_async(reject())

    assert exc_info.value.status_code == status.HTTP_502_BAD_GATEWAY
    assert exc_info.value.detail == ASC_KEY_REJECTED_DETAIL
