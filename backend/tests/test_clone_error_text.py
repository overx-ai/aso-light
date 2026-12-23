"""Bug 038: ASC failures reach clone results as fixed text, never raw Python."""

from __future__ import annotations

import pytest

from app.models.clone_operation import CloneOperation
from app.models.subscription import Subscription
from app.services.asc.clone import SubscriptionCloner
from app.services.asc.errors import (
    ASC_KEY_REJECTED_DETAIL,
    ASC_UNREACHABLE_DETAIL,
    ASCAPIError,
    ASCNetworkError,
)

PRIVATE_HOST = "10.0.0.5"


def _network_error() -> ASCNetworkError:
    return ASCNetworkError(ConnectionError(f"{PRIVATE_HOST}:443 refused"))


def test_network_error_message_is_fixed_text():
    cause = ConnectionError(f"{PRIVATE_HOST}:443 refused")
    exc = ASCNetworkError(cause)
    assert str(exc) == ASC_UNREACHABLE_DETAIL
    assert exc.cause is cause


class _FailingPricing:
    def __init__(self, exc: ASCAPIError) -> None:
        self.exc = exc

    async def get_subscription_detail(self, asc_id: str):
        raise self.exc


@pytest.mark.parametrize(
    ("exc", "expected"),
    [(_network_error(), ASC_UNREACHABLE_DETAIL), (ASCAPIError(401, {"errors": []}), ASC_KEY_REJECTED_DETAIL)],
)
async def test_failed_clone_step_carries_fixed_text(exc, expected):
    cloner = SubscriptionCloner(_FailingPricing(exc), session=None, app_id=1, app_asc_id="a", operation=CloneOperation())
    source = Subscription(asc_subscription_id="s1", group_id=1)

    result = await cloner.clone(source, "new.id", None, scope={})

    step = result["steps"][-1]
    assert step["status"] == "failed"
    assert expected in step["detail"]
    assert expected in result["errors"][0]
    assert PRIVATE_HOST not in step["detail"] + result["errors"][0]
