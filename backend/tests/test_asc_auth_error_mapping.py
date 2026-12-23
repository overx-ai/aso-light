"""Bug 027: an Apple 401/403 must not reach the browser as our own 401,
which the frontend reads as "session expired" and logs the user out."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

from _async_harness import run_async  # noqa: E402

from app.api.v1 import pricing  # noqa: E402
from app.api.v1._deps import asc_http_exception  # noqa: E402
from app.services.asc.errors import (  # noqa: E402
    ASC_KEY_REJECTED_DETAIL,
    ASC_UNREACHABLE_DETAIL,
    ASCAPIError,
    ASCNetworkError,
    ASCRateLimitError,
)


class _FakeClient:
    async def __aenter__(self) -> "_FakeClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


class _RejectingPricingService:
    def __init__(self, client) -> None:
        pass

    async def list_subscription_availability(self, asc_subscription_id: str):
        raise ASCAPIError(401, {"errors": [{"detail": "NOT_AUTHORIZED"}]})


def test_an_apple_401_from_a_pricing_route_is_a_502(monkeypatch):
    app = SimpleNamespace(id=1)

    async def _app(app_id, user_id, session):
        return app

    async def _sub(sub_id, app_id, session):
        return SimpleNamespace(asc_subscription_id="sub-1")

    async def _client(app, session):
        return _FakeClient()

    monkeypatch.setattr(pricing, "_get_verified_app", _app)
    monkeypatch.setattr(pricing, "_get_verified_subscription", _sub)
    monkeypatch.setattr(pricing, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(pricing, "ASCPricingService", _RejectingPricingService)

    with pytest.raises(HTTPException) as exc_info:
        run_async(pricing.get_subscription_availability(
            app_id=1, subscription_id=1,
            current_user={"user_id": "1"}, session=None,
        ))

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == ASC_KEY_REJECTED_DETAIL


@pytest.mark.parametrize(
    "exc, expected_status",
    [
        (ASCAPIError(400, {"errors": [{"detail": "bad attr"}]}), 400),
        (ASCRateLimitError({"errors": [{"detail": "slow down"}]}), 429),
        (ASCAPIError(500, {"errors": [{"detail": "apple down"}]}), 502),
    ],
)
def test_apple_status_mapping_keeps_apples_message(exc, expected_status):
    mapped = asc_http_exception(exc)

    assert mapped.status_code == expected_status
    assert mapped.detail == exc.message


def test_a_network_error_is_a_504_without_the_python_exception_text():
    mapped = asc_http_exception(ASCNetworkError(ConnectionError("10.0.0.5:443 refused")))

    assert mapped.status_code == 504
    assert mapped.detail == ASC_UNREACHABLE_DETAIL
