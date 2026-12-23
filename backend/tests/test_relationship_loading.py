"""Bug 025: auth loaders must not pull the user's data graph, and delete cascades must hold.

Every REST call runs ``load_active_user``, every MCP call the PAT verifier,
and most app routes ``_get_verified_app``. None of them reads a relationship,
so none may issue SQL against the tables hanging off a user's apps.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1._deps import _get_verified_app
from app.api.v1.credentials import delete_credential
from app.core.security import encrypt_value, generate_pat, hash_password, load_active_user
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.mcp.auth import PATTokenVerifier
from app.models.analytics import KIND_DOWNLOADS, AppAnalyticsDaily
from app.models.app import App
from app.models.asa import ASACampaign, ASACredential, ASAOrg
from app.models.credential import ASCCredential
from app.models.iap import IAPPrice, InAppPurchase
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.metadata import AppMetadataLocalization
from app.models.personal_access_token import PersonalAccessToken
from app.models.price_version import PriceVersion
from app.models.revenuecat_credential import RevenueCatCredential
from app.models.subscription import Subscription, SubscriptionGroup, SubscriptionPrice
from app.models.territory import Territory
from app.models.user import User
from app.models.visibility import KeywordVisibilitySnapshot, KeywordVisibilityWatch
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


async def _seed_rows_without_an_orm_cascade(g: SeededGraph) -> tuple[int, int]:
    async with async_session_factory() as session:
        asa = ASACredential(
            user_id=g.user_id, name="asa", key_id="k",
            client_id_ciphertext="c", team_id_ciphertext="t", private_key_ciphertext="x",
        )
        session.add(asa)
        await session.flush()
        org = ASAOrg(
            credential_id=asa.id, asa_org_id=1, name="o", currency="USD", timezone="UTC",
        )
        watch = KeywordVisibilityWatch(app_id=g.app_id, text="kw", country="us")
        session.add_all([org, watch])
        await session.flush()
        campaign = ASACampaign(
            org_id=org.id, asa_campaign_id=1, app_id=g.app_id, app_adam_id="1", name="c",
            status="ENABLED",
        )
        session.add_all([
            campaign,
            KeywordVisibilitySnapshot(watch_id=watch.id, polled_at=datetime.now(timezone.utc)),
            PriceVersion(
                user_id=g.user_id, app_id=g.app_id, product_kind="iap", product_ref_id=g.iap_id,
                product_id="p.i", version=1, source="apply", items=[],
            ),
            AppMetadataLocalization(
                app_id=g.app_id, kind="app_info", asc_localization_id="l", asc_parent_id="p",
                locale="en-US",
            ),
        ])
        await session.commit()
        return campaign.id, watch.id


@pytest.mark.parametrize("enforced", [False, True], ids=["sqlite", "like-postgres"])
def test_deleting_a_credential_leaves_nothing_that_points_at_its_apps(
    graph: SeededGraph, enforced: bool,
):
    campaign_id, watch_id = run_async(_seed_rows_without_an_orm_cascade(graph))

    async def go() -> tuple[list[str], int | None, int]:
        # One connection throughout: the pool could hand the last PRAGMA to another one,
        # and SQLite ignores the PRAGMA inside a transaction.
        async with engine.connect() as conn:
            await conn.execute(text(f"PRAGMA foreign_keys={'ON' if enforced else 'OFF'}"))
            assert await conn.scalar(text("PRAGMA foreign_keys")) == enforced
            await conn.commit()
            try:
                async with AsyncSession(conn) as session:
                    await delete_credential(
                        graph.credential_id, 1, {"user_id": str(graph.user_id)}, session,
                    )
                    await session.commit()
            finally:
                await conn.rollback()
                await conn.execute(text("PRAGMA foreign_keys=OFF"))
        async with async_session_factory() as session:
            leftovers = [
                str(fk.parent)
                for table in Base.metadata.tables.values()
                for fk in table.foreign_keys
                if fk.column is App.__table__.c.id
                and await session.scalar(
                    select(func.count()).select_from(table).where(fk.parent == graph.app_id)
                )
            ]
            campaign = await session.get_one(ASACampaign, campaign_id)
            snapshots = await _count(
                session, KeywordVisibilitySnapshot, KeywordVisibilitySnapshot.watch_id == watch_id,
            )
            return leftovers, campaign.app_id, snapshots

    assert run_async(go()) == ([], None, 0)


def test_deleting_a_credential_deletes_the_revenuecat_keys_of_its_apps(graph: SeededGraph):
    async def go() -> int:
        async with async_session_factory() as session:
            key = RevenueCatCredential(
                user_id=graph.user_id, name="rc", project_id="p", secret_key_encrypted="x",
            )
            session.add(key)
            await session.flush()
            (await session.get_one(App, graph.app_id)).revenuecat_credential_id = key.id
            await session.commit()
        await _delete_credential(graph, confirm_app_count=1)
        async with async_session_factory() as session:
            return await _count(
                session, RevenueCatCredential, RevenueCatCredential.user_id == graph.user_id,
            )

    assert run_async(go()) == 0


def test_deleting_a_replaced_credential_keeps_the_analytics_of_its_former_apps(graph: SeededGraph):
    async def go() -> tuple[int, int | None]:
        async with async_session_factory() as session:
            new_key = ASCCredential(
                user_id=graph.user_id, name="new", issuer_id="i", key_id="k2",
                private_key_encrypted=encrypt_value("k"),
            )
            session.add_all([
                new_key,
                AppAnalyticsDaily(
                    app_id=graph.app_id, credential_id=graph.credential_id,
                    report_kind=KIND_DOWNLOADS, date=date(2026, 1, 1), dim_hash="h",
                ),
            ])
            await session.flush()
            (await session.get_one(App, graph.app_id)).credential_id = new_key.id
            await session.commit()
        await _delete_credential(graph, confirm_app_count=0)
        async with async_session_factory() as session:
            return new_key.id, await session.scalar(
                select(AppAnalyticsDaily.credential_id)
                .where(AppAnalyticsDaily.app_id == graph.app_id)
            )

    new_key_id, analytics_key_id = run_async(go())
    assert analytics_key_id == new_key_id
