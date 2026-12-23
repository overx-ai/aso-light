"""Bug 125: users of the same Apple app never reach each other's Apple Ads data."""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException

from app.api.v1 import asa_app
from app.db.session import async_session_factory
from app.models.asa import ASAKeyword, ASANegativeKeyword, ASAOrg
from app.schemas.asa import AddNegativeKeywordsRequest
from tests._async_harness import run_async
from tests.test_asa_analytics_scoping import _ensure_schema, _seed_second_app, _seed_tenant


async def _seed() -> tuple[dict, dict]:
    await _ensure_schema()
    adam_id = uuid.uuid4().hex[:12]
    async with async_session_factory() as session:
        owner = await _seed_tenant(session, shared_adam_id=adam_id)
        other = await _seed_tenant(session, shared_adam_id=adam_id)
        await _seed_second_app(session, owner, adam_id=uuid.uuid4().hex[:12])
        owner["asa_org_id"] = (await session.get_one(ASAOrg, owner["org_id"])).asa_org_id
        owner["ad_group_id"] = (await session.get_one(ASAKeyword, owner["keyword_id"])).ad_group_id
        negatives = [
            ASANegativeKeyword(campaign_id=owner["campaign_id"], asa_negative_keyword_id=1, text="a", match_type="EXACT"),
            ASANegativeKeyword(ad_group_id=owner["ad_group_id"], asa_negative_keyword_id=2, text="b", match_type="EXACT"),
        ]
        session.add_all(negatives)
        await session.flush()
        owner["negative_ids"] = [n.id for n in negatives]
        await session.commit()
    return owner, other


@pytest.fixture
def tenants() -> tuple[dict, dict]:
    return run_async(_seed())


def _call(route, tenant: dict, **kwargs):
    async def go():
        async with async_session_factory() as session:
            return await route(
                app_id=tenant["app_id"], current_user={"user_id": str(tenant["user_id"])}, session=session, **kwargs,
            )

    return run_async(go())


def test_each_user_lists_only_their_own_campaigns_of_the_app(tenants):
    for tenant in tenants:
        campaigns = _call(asa_app.list_campaigns_for_app, tenant, status_filter=None)
        assert [c.id for c in campaigns] == [tenant["campaign_id"]]


READS = {
    "ad groups": (asa_app.list_ad_groups_for_campaign, lambda o: {"campaign_id": o["campaign_id"]}),
    "keywords": (asa_app.list_keywords_for_ad_group, lambda o: {"ad_group_id": o["ad_group_id"]}),
    "campaign negatives": (asa_app.list_negative_keywords, lambda o: {"campaign_id": o["campaign_id"]}),
    "ad group negatives": (asa_app.list_negative_keywords, lambda o: {"ad_group_id": o["ad_group_id"]}),
}


@pytest.mark.parametrize(("route", "ids"), READS.values(), ids=READS.keys())
def test_only_the_owner_can_open_what_is_inside_a_campaign(tenants, route, ids):
    owner, other = tenants

    assert len(_call(route, owner, **ids(owner))) == 1
    with pytest.raises(HTTPException) as refused:
        _call(route, other, **ids(owner))
    assert refused.value.status_code == 404


WRITES = {
    "add to campaign": (asa_app.add_negative_keywords, lambda o: {"body": _addition("CAMPAIGN", o["campaign_id"])}),
    "add to ad group": (asa_app.add_negative_keywords, lambda o: {"body": _addition("AD_GROUP", o["ad_group_id"])}),
    "remove from campaign": (
        asa_app.remove_negative_keyword, lambda o: {"negative_keyword_id": o["negative_ids"][0]},
    ),
    "remove from ad group": (
        asa_app.remove_negative_keyword, lambda o: {"negative_keyword_id": o["negative_ids"][1]},
    ),
}


def _addition(scope: str, scope_id: int) -> AddNegativeKeywordsRequest:
    return AddNegativeKeywordsRequest(
        scope=scope, scope_id=scope_id, keywords=[{"text": "free", "match_type": "EXACT"}],
    )


REFUSALS = WRITES | {
    "search-term report": (
        asa_app.search_term_report_route,
        lambda o: {"ad_group_id": o["ad_group_id"], "days": 30, "min_impressions": None},
    ),
}


@pytest.mark.parametrize(("route", "ids"), REFUSALS.values(), ids=REFUSALS.keys())
def test_a_refusal_does_not_tell_that_someone_elses_id_exists(tenants, route, ids):
    owner, other = tenants
    unused = {"campaign_id": 10**6, "ad_group_id": 10**6, "negative_ids": [10**6] * 2}

    answers = []
    for target in (owner, unused):
        with pytest.raises(HTTPException) as refused:
            _call(route, other, **ids(target))
        answers.append((refused.value.status_code, refused.value.detail))
    assert answers == [(404, asa_app.NOT_FOUND_DETAIL)] * 2


class _FakeApple:
    def __init__(self) -> None:
        self.org_ids: list[int] = []

    async def request(self, _method, _path, *, org_id, json=None):
        self.org_ids.append(org_id)
        return {"data": [{"id": 3, "text": "free", "matchType": "EXACT"}]}

    async def aclose(self) -> None:
        pass


@pytest.mark.parametrize(("route", "ids"), WRITES.values(), ids=WRITES.keys())
def test_the_owner_writes_with_their_own_key_and_organization(tenants, monkeypatch, route, ids):
    owner, _ = tenants
    apple = _FakeApple()
    used_keys = []

    async def connect(credential):
        used_keys.append(credential.id)
        return apple

    monkeypatch.setattr(asa_app.ASAClient, "from_credential", connect)

    _call(route, owner, **ids(owner))

    assert used_keys == [owner["credential_id"]]
    assert apple.org_ids == [owner["asa_org_id"]]
