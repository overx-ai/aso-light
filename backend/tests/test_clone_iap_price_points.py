"""Bug 101: a cloned in-app purchase is priced with price point ids of its own."""
from __future__ import annotations

import base64
import json
import uuid

import pytest
from sqlalchemy import select

from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.models.app import App
from app.models.clone_operation import CloneOperation
from app.models.credential import ASCCredential
from app.models.iap import IAPPrice, InAppPurchase
from app.models.territory import Territory
from app.models.user import User
from app.services.asc.clone import IAPCloner
from app.services.asc.price_point_cache import compute_price_point_id
from tests._async_harness import run_async

PRICES_ONLY = {"localizations": False, "price_schedule": True, "screenshot": False}
SOURCE, TARGET = "1111", "2222"


class _Pricing:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def get_iap_detail(self, _asc_iap_id):
        return {"attributes": {"inAppPurchaseType": "CONSUMABLE"}}

    async def list_iaps(self, _app_id):
        return []

    async def create_iap(self, **_kwargs):
        return {"id": self.target}

    async def set_iap_price(self, **kwargs):
        self.sent.append(kwargs)


def _decoded(price_point_id: str) -> dict:
    return json.loads(base64.b64decode(price_point_id + "=" * (-len(price_point_id) % 4)))


async def _clone(stored: dict[str, str | None]) -> tuple[dict, list[dict], str]:
    """Clones a purchase whose local prices hold ``stored`` ids, by alpha-2 territory."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"clone-iap-{suffix}@example.com", password_hash="x", name="Owner")
        session.add(user)
        await session.flush()
        cred = ASCCredential(
            user_id=user.id, name="ASC", issuer_id=suffix, key_id=suffix, private_key_encrypted="enc",
        )
        session.add(cred)
        await session.flush()
        app = App(
            credential_id=cred.id, asc_app_id=suffix, bundle_id=f"ai.overx.{suffix}", name="App", platform="ios",
        )
        session.add(app)
        await session.flush()
        source = InAppPurchase(
            app_id=app.id, asc_iap_id=f"{SOURCE}{suffix}", name="Coins", product_id="coins", iap_type="CONSUMABLE",
        )
        session.add(source)
        await session.flush()
        for code, price_point_id in stored.items():
            territory = await session.scalar(select(Territory).where(Territory.code == code))
            if territory is None:
                territory = Territory(code=code, name=code, currency_code="USD")
                session.add(territory)
                await session.flush()
            session.add(IAPPrice(
                iap_id=source.id, territory_id=territory.id, price_point_id=price_point_id,
                customer_price=1.99, proceeds=1.4,
            ))
        await session.flush()

        pricing = _Pricing()
        pricing.target = f"{TARGET}{suffix}"
        result = await IAPCloner(pricing, session, app.id, suffix, CloneOperation()).clone(source, f"coins.{suffix}", None, PRICES_ONLY)
        await session.rollback()
    return result, pricing.sent, pricing.target


def test_the_price_points_name_the_new_product():
    result, sent, target = run_async(_clone({
        "US": compute_price_point_id(SOURCE, "USA", "10020"),
        "DE": compute_price_point_id(SOURCE, "DEU", "10035"),
    }))

    assert result["errors"] == []
    [call] = sent
    assert call["iap_id"] == target
    assert {e["territory_code"]: _decoded(e["price_point_id"]) for e in call["price_entries"]} == {
        "US": {"s": target, "t": "USA", "p": "10020"},
        "DE": {"s": target, "t": "DEU", "p": "10035"},
    }


@pytest.mark.parametrize("broken", ["not-an-id", None])
def test_an_unreadable_stored_price_fails_the_step_and_sends_nothing(broken):
    result, sent, _ = run_async(_clone({"US": compute_price_point_id(SOURCE, "USA", "10020"), "DE": broken}))

    step = result["steps"][-1]
    assert (step["name"], step["status"]) == ("price_schedule", "failed")
    assert "DE" in step["detail"] and "US" not in step["detail"]
    assert result["errors"] == [f"price_schedule: {step['detail']}"]
    assert sent == []
