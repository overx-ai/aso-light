"""Spec 027: one failing app, product or domain never stops the rest of the daily sync."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from app.db.session import async_session_factory
from app.jobs import daily_sync
from app.models.app import App
from app.models.iap import InAppPurchase
from app.models.visibility import KeywordVisibilityWatch
from app.services.asc.client import ASCClient
from app.services.asc.errors import ASCAPIError, CredentialDecryptError
from app.services.keywords import throttle
from app.services.keywords.itunes_search import ITunesSearchError
from app.services.keywords.tracker import MAX_FAILURES_IN_A_ROW, KeywordRankingTracker, RankingRefresh
from tests._async_harness import run_async
from tests.test_pricing_fixes import _seed_iap_fixture, _StubClient

PLIST = Path(__file__).resolve().parents[2] / "ops" / "ai.overx.aso-sync.plist"


@pytest.fixture
def world(monkeypatch):
    """Two apps with one key, an in-app purchase and a watch each; every service call is recorded."""
    calls: list[tuple[str, int]] = []
    state = SimpleNamespace(calls=calls, fail={}, refreshes=[], searching=0)

    def answer(kind: str, app_id: int):
        calls.append((kind, app_id))
        if error := state.fail.get((kind, app_id)) or state.fail.get(kind):
            raise error

    async def prices(session, client, iap):
        answer("prices", iap.app_id)
        return [object()] * 3

    async def analytics(session, *, app, client):
        answer("analytics", app.id)
        return {"enrolled": True, "rows": 7}

    async def one_at_a_time(kind: str, app_id: int):
        state.searching += 1
        assert state.searching == 1
        await asyncio.sleep(0)
        state.searching -= 1
        answer(kind, app_id)

    async def refresh(self, app_id):
        await one_at_a_time("ranks", app_id)
        return state.refreshes.pop(0) if state.refreshes else RankingRefresh(recorded=2)

    async def poll(watch, session):
        await one_at_a_time("watch", watch.app_id)

    monkeypatch.setattr(daily_sync, "sync_iap_prices", prices)
    monkeypatch.setattr(daily_sync, "sync_app_analytics", analytics)
    monkeypatch.setattr(daily_sync, "poll_watch", poll)
    monkeypatch.setattr(KeywordRankingTracker, "refresh_rankings", refresh)
    monkeypatch.setattr(ASCClient, "from_credential", lambda credential: _StubClient())

    async def seed():
        first, _, _ = await _seed_iap_fixture()
        async with async_session_factory() as session:
            app = await session.get(App, first)
            second = App(
                credential_id=app.credential_id, asc_app_id="2", bundle_id="b", name="Second", platform="ios",
            )
            session.add(second)
            await session.flush()
            session.add(InAppPurchase(
                app_id=second.id, asc_iap_id="iap-2", name="Gems", product_id="gems", iap_type="CONSUMABLE",
            ))
            session.add_all(
                KeywordVisibilityWatch(app_id=i, text="timer", country="us") for i in (first, second.id)
            )
            await session.commit()
            return first, second.id

    state.first, state.second = run_async(seed())
    state.run = lambda: run_async(daily_sync.main())
    yield state
    throttle.reset_itunes_throttle()


ALL = ("prices", "analytics", "ranks", "watch")


def test_every_app_is_synced_one_domain_at_a_time(world, caplog):
    caplog.set_level("INFO", logger=daily_sync.logger.name)

    assert world.run() == 0
    assert world.calls == [(kind, app) for app in (world.first, world.second) for kind in ALL]
    summaries = [r.getMessage() for r in caplog.records if "prices" in r.getMessage()]
    assert len(summaries) == 2
    assert throttle._interval == daily_sync.SEARCH_INTERVAL_SECONDS


@pytest.mark.parametrize("error", [
    ASCAPIError(500, {"errors": [{"detail": "server error"}]}), RuntimeError("bug"),
], ids=["apple", "unexpected"])
def test_a_failed_price_sync_stops_neither_the_app_nor_the_next(world, error):
    world.fail["prices", world.first] = error

    assert world.run() == 1
    assert world.calls == [(kind, app) for app in (world.first, world.second) for kind in ALL]


def test_a_key_that_cannot_be_used_still_leaves_the_searches(world, monkeypatch):
    def broken(credential):
        raise CredentialDecryptError("unreadable key")

    monkeypatch.setattr(ASCClient, "from_credential", broken)

    assert world.run() == 1
    assert world.calls == [(kind, app) for app in (world.first, world.second) for kind in ("ranks", "watch")]


def test_a_key_that_cannot_sign_still_leaves_the_searches(world, monkeypatch):
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        Encoding.PEM, PrivateFormat.PKCS8, NoEncryption(),
    ).decode()
    monkeypatch.setattr(ASCClient, "from_credential", lambda credential: ASCClient("issuer", "key", rsa_key))

    assert world.run() == 1
    assert world.calls == [(kind, app) for app in (world.first, world.second) for kind in ("ranks", "watch")]


def test_a_revoked_key_is_not_tried_for_every_product(world):
    world.fail["prices"] = ASCAPIError(401, {"errors": [{"detail": "NOT_AUTHORIZED"}]})

    assert world.run() == 1
    assert [c for c in world.calls if c[0] in ("prices", "analytics")] == [("prices", world.first)]


def test_keywords_beyond_one_refresh_are_checked_too(world):
    world.refreshes = [RankingRefresh(recorded=250, remaining=50), RankingRefresh(recorded=50)]

    assert world.run() == 0
    assert [c for c in world.calls if c[0] == "ranks"] == [
        ("ranks", world.first), ("ranks", world.first), ("ranks", world.second),
    ]


def test_failed_searches_inside_a_refresh_fail_the_run(world):
    world.refreshes = [RankingRefresh(recorded=9, failed=1)]

    assert world.run() == 1


def test_searches_stop_when_apple_refuses(world):
    world.refreshes = [RankingRefresh(recorded=9, failed=MAX_FAILURES_IN_A_ROW, remaining=200)]
    world.fail["watch"] = ITunesSearchError()

    assert world.run() == 1
    assert [c for c in world.calls if c[0] in ("ranks", "watch")] == [("ranks", world.first)]
    assert ("prices", world.second) in world.calls


def test_the_plist_names_no_user_path():
    text = PLIST.read_text()
    assert "/Users/" not in text
    assert "__REPO__" in text
