"""Bug 025: auth loaders must not pull the user's data graph, and delete cascades must hold.

Every REST call runs ``load_active_user``, every MCP call the PAT verifier,
and most app routes ``_get_verified_app``. None of them reads a relationship,
so none may issue SQL against the tables hanging off a user's apps.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import InvalidRequestError

from app.api.v1._deps import _get_verified_app
from app.api.v1.credentials import delete_credential
from app.core.security import encrypt_value, generate_pat, hash_password, load_active_user
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.mcp.auth import PATTokenVerifier
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.iap import IAPPrice, InAppPurchase
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.personal_access_token import PersonalAccessToken
from app.models.subscription import Subscription, SubscriptionGroup, SubscriptionPrice
from app.models.territory import Territory
from app.models.user import User
from tests._async_harness import run_async
from tests._query_log import capture_sql

GRAPH_TABLES = (
    "keyword_rankings",
    "subscription_prices",
    "iap_prices",
    "in_app_purchases",
    "keyword_trackings",
)
RANKINGS_PER_TRACKING = 3


@dataclass(frozen=True)
class SeededGraph:
    user_id: int
    credential_id: int
    app_id: int
    tracking_id: int
    subscription_id: int
    iap_id: int
    pat: str


async def _count(session, model, *where) -> int:
    stmt = select(func.count()).select_from(model)
    if where:
        stmt = stmt.where(*where)
    return (await session.execute(stmt)).scalar_one()


async def _seed_graph(*, with_app: bool = True) -> SeededGraph:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = uuid.uuid4().hex[:8]
    plaintext, token_hash = generate_pat()
    async with async_session_factory() as session:
        user = User(email=f"graph-{suffix}@x.x", password_hash=hash_password("xxxxxxxx"), name="G")
        session.add(user)
        await session.flush()
        session.add(PersonalAccessToken(user_id=user.id, name="mcp", token_hash=token_hash))
        cred = ASCCredential(
            user_id=user.id, name="asc", issuer_id="i", key_id="k",
            private_key_encrypted=encrypt_value("k"),
        )
        session.add(cred)
        await session.flush()
        if not with_app:
            await session.commit()
            return SeededGraph(user.id, cred.id, 0, 0, 0, 0, plaintext)

        territory = Territory(code=suffix[:3].upper(), name="T", currency_code="USD")
        app = App(credential_id=cred.id, asc_app_id=f"a-{suffix}", bundle_id="b", name="n", platform="ios")
        keyword = Keyword(text=f"kw-{suffix}", locale="en-US")
        session.add_all([territory, app, keyword])
        await session.flush()

        tracking = KeywordTracking(app_id=app.id, keyword_id=keyword.id)
        group = SubscriptionGroup(app_id=app.id, asc_group_id="g", name="g")
        iap = InAppPurchase(app_id=app.id, asc_iap_id="i", name="i", product_id="p.i", iap_type="CONSUMABLE")
        session.add_all([tracking, group, iap])
        await session.flush()

        subscription = Subscription(group_id=group.id, asc_subscription_id="s", name="s", product_id="p.s")
        session.add(subscription)
        await session.flush()

        session.add_all(
            [
                KeywordRanking(
                    tracking_id=tracking.id, territory_id=territory.id, rank=i,
                    recorded_at=datetime.now(timezone.utc),
                )
                for i in range(RANKINGS_PER_TRACKING)
            ]
            + [
                SubscriptionPrice(
                    subscription_id=subscription.id, territory_id=territory.id,
                    customer_price=1.0, proceeds=0.7,
                ),
                IAPPrice(iap_id=iap.id, territory_id=territory.id, customer_price=1.0, proceeds=0.7),
            ]
        )
        await session.commit()
        return SeededGraph(user.id, cred.id, app.id, tracking.id, subscription.id, iap.id, plaintext)


@pytest.fixture
def graph() -> SeededGraph:
    return run_async(_seed_graph())


async def _graph_sql_for(loader) -> list[str]:
    with capture_sql(engine) as log:
        await loader()
    return log.touching(*GRAPH_TABLES)


def test_load_active_user_does_not_load_the_data_graph(graph: SeededGraph):
    async def load():
        async with async_session_factory() as session:
            await load_active_user(str(graph.user_id), session)

    assert run_async(_graph_sql_for(load)) == []


def test_pat_verifier_does_not_load_the_data_graph(graph: SeededGraph):
    async def load():
        assert await PATTokenVerifier().verify_token(graph.pat) is not None

    assert run_async(_graph_sql_for(load)) == []


def test_get_verified_app_does_not_load_the_data_graph(graph: SeededGraph):
    async def load():
        async with async_session_factory() as session:
            await _get_verified_app(graph.app_id, graph.user_id, session)

    assert run_async(_graph_sql_for(load)) == []


def test_unloaded_relationship_refuses_implicit_sql(graph: SeededGraph):
    async def go():
        async with async_session_factory() as session:
            app = await session.get(App, graph.app_id)
            with pytest.raises(InvalidRequestError):
                app.keyword_trackings

    run_async(go())


def test_many_to_one_resolves_from_the_identity_map(graph: SeededGraph):
    async def go():
        async with async_session_factory() as session:
            app = await session.get(App, graph.app_id)
            tracking = await session.get(KeywordTracking, graph.tracking_id)
            assert tracking.app is app

    run_async(go())


async def _delete_and_commit(model, pk: int) -> None:
    async with async_session_factory() as session:
        obj = (await session.execute(select(model).where(model.id == pk))).scalar_one()
        await session.delete(obj)
        await session.commit()


def test_deleting_a_subscription_removes_its_prices(graph: SeededGraph):
    async def go():
        await _delete_and_commit(Subscription, graph.subscription_id)
        async with async_session_factory() as session:
            return await _count(
                session, SubscriptionPrice, SubscriptionPrice.subscription_id == graph.subscription_id,
            )

    assert run_async(go()) == 0


def test_deleting_an_iap_removes_its_prices(graph: SeededGraph):
    async def go():
        await _delete_and_commit(InAppPurchase, graph.iap_id)
        async with async_session_factory() as session:
            return await _count(session, IAPPrice, IAPPrice.iap_id == graph.iap_id)

    assert run_async(go()) == 0


def test_deleting_a_tracking_removes_its_rankings(graph: SeededGraph):
    async def go():
        await _delete_and_commit(KeywordTracking, graph.tracking_id)
        async with async_session_factory() as session:
            return await _count(session, KeywordRanking, KeywordRanking.tracking_id == graph.tracking_id)

    assert run_async(go()) == 0


async def _delete_credential(g: SeededGraph, confirm_app_count: int | None) -> dict[str, str]:
    async with async_session_factory() as session:
        result = await delete_credential(
            g.credential_id, confirm_app_count, {"user_id": str(g.user_id)}, session,
        )
        await session.commit()
        return result


async def _credential_exists(g: SeededGraph) -> bool:
    async with async_session_factory() as session:
        return await _count(session, ASCCredential, ASCCredential.id == g.credential_id) == 1


def test_credential_delete_with_apps_is_refused_without_confirmation(graph: SeededGraph):
    with pytest.raises(HTTPException) as exc:
        run_async(_delete_credential(graph, confirm_app_count=None))
    assert exc.value.status_code == 409
    assert "1 app(s)" in exc.value.detail
    assert run_async(_credential_exists(graph))


def test_credential_delete_without_apps_succeeds():
    g = run_async(_seed_graph(with_app=False))
    run_async(_delete_credential(g, confirm_app_count=0))
    assert not run_async(_credential_exists(g))


def test_confirmed_credential_delete_destroys_the_app_graph(graph: SeededGraph):
    run_async(_delete_credential(graph, confirm_app_count=1))

    async def remaining() -> dict[str, int]:
        async with async_session_factory() as session:
            return {
                "apps": await _count(session, App, App.id == graph.app_id),
                "rankings": await _count(
                    session, KeywordRanking, KeywordRanking.tracking_id == graph.tracking_id,
                ),
                "subscription_prices": await _count(
                    session, SubscriptionPrice,
                    SubscriptionPrice.subscription_id == graph.subscription_id,
                ),
                "iap_prices": await _count(session, IAPPrice, IAPPrice.iap_id == graph.iap_id),
            }

    assert set(run_async(remaining()).values()) == {0}
