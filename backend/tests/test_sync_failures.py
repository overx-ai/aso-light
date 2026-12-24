"""Bug 146: a sync says what Apple refused, and fails when Apple refused everything."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks, HTTPException
from fastmcp.exceptions import ToolError
from sqlalchemy import event, select

from app.api.v1 import apps as rest
from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.mcp.server import mcp
from app.mcp.tools import apps as mcp_apps
from app.models.asa import ASACredential, ASASearchTerm
from app.models.user import User
from app.services.asa import sync as asa_sync
from app.services.asa.errors import TOKEN_REQUEST_FAILED, ASAAPIError
from app.services.asc import client as client_module
from app.services.asc.errors import (
    ASC_KEY_REJECTED_DETAIL,
    ASCAPIError,
    CredentialDecryptError,
)
from app.services.asc.price_point_cache import PricePointCache, compute_price_point_id
from app.services.keywords.itunes_search import ITunesSearchService
from tests._async_harness import run_async
from tests.test_app_analytics_upsert_dedupe import _ensure_schema
from tests.test_apps_sync_rebinding import _FakeClient, _patch, _seed_two_credentials
from tests.test_asa_search_term_metrics import _stub_apple

REJECTED = ASCAPIError(401, {"errors": [{"detail": "NOT_AUTHORIZED"}]})
BROAD, NARROW = "broad-build-key", "narrow-key"


@pytest.fixture
def broken_keys(monkeypatch) -> dict[str, Exception]:
    _patch(monkeypatch)
    broken: dict[str, Exception] = {}

    class Client(_FakeClient):
        @classmethod
        def from_credential(cls, credential):
            if error := broken.get(credential.name):
                raise error
            return cls()

    monkeypatch.setattr(client_module, "ASCClient", Client)
    monkeypatch.setattr(ITunesSearchService, "backfill_icons", AsyncMock())
    monkeypatch.setattr(mcp_apps, "schedule_brainstorm", lambda ids: None)
    return broken


async def _sync_rest(user_id: int):
    async with async_session_factory() as session:
        return await rest.sync_apps(BackgroundTasks(), None, {"user_id": str(user_id)}, session)


async def _sync_mcp(_user_id: int):
    return await (await mcp.get_tool("apps_sync")).fn()


@pytest.fixture(params=[(_sync_rest, HTTPException), (_sync_mcp, ToolError)], ids=["rest", "mcp"])
def surface(request):
    return request.param


async def _user_with_two_keys(monkeypatch) -> int:
    await _ensure_schema()
    async with async_session_factory() as session:
        broad, _ = await _seed_two_credentials(session)
        await session.commit()
        user_id = broad.user_id
    monkeypatch.setattr(
        mcp_context, "get_access_token", lambda: SimpleNamespace(claims={"user_id": str(user_id)}),
    )
    return user_id


def test_a_refused_key_is_named_and_the_other_one_is_synced(monkeypatch, broken_keys, surface):
    broken_keys[BROAD] = REJECTED

    async def go():
        return await surface[0](await _user_with_two_keys(monkeypatch))

    result = run_async(go())
    assert (result.synced, result.failures) == (1, [f"{BROAD}: {ASC_KEY_REJECTED_DETAIL}"])


def test_only_refused_keys_are_an_error(monkeypatch, broken_keys, surface):
    broken_keys |= {BROAD: REJECTED, NARROW: CredentialDecryptError("unreadable key")}

    async def go():
        user_id = await _user_with_two_keys(monkeypatch)
        with pytest.raises(surface[1]) as error:
            await surface[0](user_id)
        return error.value

    error = run_async(go())
    text = getattr(error, "detail", str(error))
    assert f"{BROAD}: {ASC_KEY_REJECTED_DETAIL}" in text and f"{NARROW}: unreadable key" in text
    assert getattr(error, "status_code", 502) == 502


def _tier(alpha3: str, price: float = 0.99) -> dict:
    return {"price_point_id": compute_price_point_id("s1", alpha3, "1"), "customer_price": price}


@pytest.fixture
def tiers(monkeypatch, tmp_path):
    monkeypatch.setattr("app.services.asc.price_point_cache._CACHE_ROOT", tmp_path)
    failing: dict[str, Exception] = {}

    class Apple:
        async def get_price_points(self, _product_id, territory_code):
            if error := failing.get(territory_code):
                raise error
            return [_tier(territory_code)]

    cache = PricePointCache()
    return failing, lambda *codes: run_async(cache.fetch_and_cache_all(list(codes), "s1", Apple()))


def test_a_country_that_failed_is_not_counted_as_synced(tiers):
    failing, sync = tiers
    failing |= {"DEU": ASCAPIError(500, {"errors": [{"detail": "server error"}]}), "FRA": RuntimeError("secret path")}

    result = sync("US", "DE", "FR")

    assert (result.territories_synced, result.territories_failed) == (1, 2)
    assert "server error" in result.failure and "secret" not in result.failure
    # US is stored by now: every country that is still missing failed.
    with pytest.raises(ASCAPIError):
        sync("US", "DE", "FR")
    failing.clear()
    assert sync("US", "DE", "FR").territories_failed == 0


def test_a_price_tier_sync_loads_empty_and_old_countries_again(monkeypatch, tmp_path):
    monkeypatch.setattr("app.services.asc.price_point_cache._CACHE_ROOT", tmp_path)
    (tmp_path / "subscription").mkdir()
    now = datetime.now(timezone.utc)
    stored = {
        "US": (now - timedelta(days=1), [{"tier_num": "1", "customer_price": 5}]),
        "DE": (now - timedelta(days=400), [{"tier_num": "1", "customer_price": 5}]),
        "FR": (now, []),
        "JP": (now - timedelta(days=400), [{"tier_num": "1", "customer_price": 5}]),
    }
    for code, (fetched_at, tiers) in stored.items():
        (tmp_path / "subscription" / f"{code}.json").write_text(
            json.dumps({"fetched_at": fetched_at.isoformat(), "tiers": tiers}),
        )
    asked = []

    class Apple:
        async def get_price_points(self, _product_id, territory_code):
            asked.append(territory_code)
            return [] if territory_code == "JPN" else [_tier(territory_code, 7)]

    cache = PricePointCache()
    run_async(cache.fetch_and_cache_all(list(stored), "s1", Apple()))

    assert sorted(asked) == ["DEU", "FRA", "JPN"]
    prices = {code: run_async(cache.get(code))[0]["customer_price"] for code in stored}
    assert prices == {"US": 5, "DE": 7, "FR": 7, "JP": 5}


async def _sync_ads():
    await _ensure_schema()
    async with async_session_factory() as session:
        user = User(email=f"{uuid.uuid4().hex}@asa.x", password_hash="x", name="Ads")
        session.add(user)
        await session.flush()
        credential = ASACredential(
            user_id=user.id, name="ads", client_id_ciphertext="c", team_id_ciphertext="t", key_id="k",
            private_key_ciphertext="p",
        )
        session.add(credential)
        await session.flush()
        op = await asa_sync.run_sync(session=session, credential_id=credential.id, user_id=user.id)
        stored = await session.scalar(
            select(ASACredential.last_synced_at).where(ASACredential.id == credential.id)
        )
        return op.status, stored is not None, op.error_log, op.completed_at


@pytest.mark.parametrize(("broken", "error", "status", "reason"), [
    ("ASAClient.from_credential", ASAAPIError(TOKEN_REQUEST_FAILED, status=400, body="secret"), "failed", "rejected"),
    ("asa_campaigns.list_orgs_for_credential", ASAAPIError("GET /secret failed", status=500), "failed", "error 500"),
    ("asa_reports.campaign_report", RuntimeError("secret"), "partial", "Unexpected"),
    (None, None, "done", None),
], ids=["key", "organisations", "one-report", "complete"])
def test_only_a_complete_apple_ads_sync_moves_the_window(monkeypatch, broken, error, status, reason):
    _stub_apple(monkeypatch)
    if broken:
        target, name = broken.split(".")
        monkeypatch.setattr(getattr(asa_sync, target), name, AsyncMock(side_effect=error))

    got, moved, log, completed = run_async(_sync_ads())
    assert (got, moved) == (status, status == "done")
    assert completed is not None
    assert "secret" not in str(log)
    assert reason is None or reason in log[0]


def test_a_row_the_database_refuses_does_not_end_the_apple_ads_sync(monkeypatch):
    _stub_apple(monkeypatch)

    def refuse(*_args):
        raise RuntimeError("secret")

    event.listen(ASASearchTerm, "before_insert", refuse)
    try:
        status, moved, log, _ = run_async(_sync_ads())
    finally:
        event.remove(ASASearchTerm, "before_insert", refuse)

    assert (status, moved, len(log)) == ("partial", False, 1)
    assert log[0].startswith("search term report") and "secret" not in log[0]
