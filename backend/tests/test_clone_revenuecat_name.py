"""Bug 131: RevenueCat gets a name of its own for the new product, never the old one's."""

from __future__ import annotations

import pytest

from app.api.v1 import clone as clone_api
from app.mcp.server import mcp
from app.schemas.clone import CloneRequest
from tests._async_harness import run_async
from tests.test_swap_waits_for_approval import NEW_PRODUCT_ID, _World, world  # noqa: F401

SOURCE_NAMES = {"sub": "Sub", "iap": "IAP"}


@pytest.fixture
def named_world(world: _World) -> _World:  # noqa: F811
    """The products have the same names in RevenueCat as here."""
    for product, name in zip(world.rc.products, SOURCE_NAMES.values(), strict=True):
        product["display_name"] = name
    return world


def _names_sent(world: _World) -> list[str]:  # noqa: F811
    return [body["display_name"] for _, path, body in world.rc.writes if path == "products"]


@pytest.mark.parametrize("kind", ["sub", "iap"])
def test_a_clone_without_a_name_uses_the_new_product_id(named_world, kind):
    op = named_world.clone(kind)

    assert _names_sent(named_world) == [NEW_PRODUCT_ID]
    assert not [line for line in op.error_log if line.startswith("revenuecat:")]


def test_an_mcp_swap_without_a_name_uses_the_new_product_id(named_world):
    named_world.mcp_swap(swap_revenuecat=True)

    assert _names_sent(named_world) == [NEW_PRODUCT_ID]


def test_a_retry_of_a_clone_without_a_name_uses_the_new_product_id(named_world):
    named_world.rc.refused_paths = {"products"}
    failed = named_world.clone()
    named_world.rc.refused_paths = set()

    named_world.retry(failed)

    assert _names_sent(named_world) == [NEW_PRODUCT_ID]


def _clone_named(world: _World, name: str) -> None:  # noqa: F811
    body = CloneRequest(new_product_id=NEW_PRODUCT_ID, new_name=name, swap_revenuecat=True)
    run_async(world.rest(clone_api.clone_subscription, body=body, sub_id=world.ids["sub"]))


def test_a_typed_name_is_sent_as_typed(named_world):
    _clone_named(named_world, "Pro 2")

    assert _names_sent(named_world) == ["Pro 2"]


@pytest.mark.parametrize("blank", ["", "  "])
def test_a_blank_name_counts_as_no_name(named_world, blank):
    _clone_named(named_world, blank)

    assert _names_sent(named_world) == [NEW_PRODUCT_ID]


def test_the_mcp_tool_hands_apple_no_blank_name(named_world, monkeypatch):
    names: list[str | None] = []
    clone = named_world.apple.clone

    async def _record(*, new_name: str | None, **kwargs: object) -> dict:
        names.append(new_name)
        return await clone(**kwargs)

    async def _call_tool() -> None:
        tool = await mcp.get_tool("swap_subscription_product")
        await tool.run({
            "app_id": named_world.ids["app"], "subscription_id": named_world.ids["sub"],
            "new_product_id": NEW_PRODUCT_ID, "new_name": "  ",
        })

    monkeypatch.setattr(named_world.apple, "clone", _record)
    run_async(_call_tool())

    assert names == [""]
