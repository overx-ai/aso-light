"""Bug 042: a clone that failed a step must leave the source on sale."""

from __future__ import annotations

import pytest

from app.models.clone_operation import CloneOperation
from app.models.subscription import Subscription, SubscriptionGroup
from app.services.asc.clone import ARCHIVE_SKIPPED_DETAIL, SubscriptionCloner
from app.services.asc.errors import ASCAPIError

SOURCE_ASC_ID = "sub_old"
TARGET_ASC_ID = "sub_new"
ARCHIVE_ONLY_SCOPE = {
    "localizations": False,
    "price_schedule": False,
    "intro_offers": False,
    "screenshot": False,
    "auto_archive": True,
}


class _Result:
    def __init__(self, value) -> None:
        self.value = value

    def scalar_one(self):
        return self.value

    scalar_one_or_none = all = scalar_one


class _Session:
    def __init__(self) -> None:
        self.results = [
            SubscriptionGroup(id=1, app_id=1, asc_group_id="g1", name="Pro"),
            Subscription(id=2, group_id=1, asc_subscription_id=TARGET_ASC_ID),
            [],
        ]

    async def execute(self, _stmt) -> _Result:
        return _Result(self.results.pop(0))

    async def scalars(self, _stmt) -> list[list[dict]]:
        """The steps of one earlier run, which died after it made the target."""
        return [[]]

    async def commit(self) -> None:
        return None


class _Pricing:
    def __init__(
        self, availability_fails: bool = False, target_rejects_availability: bool = False,
    ) -> None:
        self.availability_fails = availability_fails
        self.target_rejects_availability = target_rejects_availability
        self.availability_posts: list[tuple[str, list[str]]] = []

    async def get_subscription_detail(self, asc_id: str) -> dict:
        return {"attributes": {}}

    async def list_subscriptions(self, group_id: str) -> list[dict]:
        return []

    async def create_subscription(self, **kwargs) -> dict:
        return {"data": {"id": TARGET_ASC_ID}}

    async def list_subscription_availability(self, asc_id: str) -> list[str]:
        if self.availability_fails:
            raise ASCAPIError(500, {"errors": []})
        return ["USA"] if asc_id == SOURCE_ASC_ID else []

    async def create_subscription_availability(
        self, subscription_id: str, available_alpha3_codes: list[str], **kwargs,
    ) -> None:
        if self.target_rejects_availability and subscription_id == TARGET_ASC_ID:
            raise ASCAPIError(409, {"errors": []})
        self.availability_posts.append((subscription_id, available_alpha3_codes))

    async def get_subscription_prices(self, asc_id: str) -> list[dict]:
        return [{"territory_code": "USA"}] if asc_id == SOURCE_ASC_ID else []

    async def has_monthly_plan(self, asc_id: str) -> bool:
        return False

    async def get_subscription_review_screenshot(self, asc_id: str) -> dict:
        return {"attributes": {}}


async def _clone(pricing: _Pricing, **scope_overrides: bool) -> dict:
    cloner = SubscriptionCloner(pricing, _Session(), app_id=1, app_asc_id="a", operation=CloneOperation())
    source = Subscription(asc_subscription_id=SOURCE_ASC_ID, group_id=1)
    scope = {**ARCHIVE_ONLY_SCOPE, **scope_overrides}
    return await cloner.clone(source, "new.id", None, scope=scope)


async def test_a_failed_step_leaves_the_source_on_sale():
    pricing = _Pricing(availability_fails=True)

    result = await _clone(pricing)

    assert pricing.availability_posts == []
    assert result["archive_status"] == "skipped"
    assert result["steps"][-1] == {
        "name": "archive_source", "status": "skipped", "detail": ARCHIVE_SKIPPED_DETAIL,
    }


@pytest.mark.parametrize(
    ("pricing", "scope_overrides"),
    [
        (_Pricing(target_rejects_availability=True), {}),
        (_Pricing(), {"price_schedule": True}),
        (_Pricing(), {"screenshot": True}),
    ],
    ids=["409-on-a-target-without-territories", "unsynced-price-cache", "undownloadable-screenshot"],
)
async def test_a_step_that_copied_nothing_leaves_the_source_on_sale(pricing, scope_overrides):
    result = await _clone(pricing, **scope_overrides)

    assert result["errors"]
    assert (SOURCE_ASC_ID, []) not in pricing.availability_posts
    assert result["archive_status"] == "skipped"


async def test_a_clean_clone_still_archives_the_source():
    pricing = _Pricing()

    result = await _clone(pricing)

    assert result["errors"] == []
    assert (SOURCE_ASC_ID, []) in pricing.availability_posts
    assert result["archive_status"] == "done"
