"""Bug 127: a negative keyword is stored once per campaign or ad group and no longer stops the sync."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

from sqlalchemy import select

from app.api.v1 import asa_app
from app.db.session import async_session_factory
from app.models.asa import ASAAdGroup, ASACampaign, ASACredential, ASANegativeKeyword, ASAOrg
from app.models.user import User
from app.schemas.asa import AddNegativeKeywordsRequest
from app.services.asa import sync as asa_sync
from tests._async_harness import run_async
from tests.test_app_analytics_upsert_dedupe import _ensure_schema
from tests.test_asa_app_ownership import _call, _seed
from tests.test_asa_search_term_metrics import _stub_apple


def _apple_has(monkeypatch, *, campaign: str, ad_group: str) -> None:
    for scope, negative in {
        "campaign": {"id": 7, "text": campaign, "matchType": "BROAD"},
        "ad_group": {"id": 8, "text": ad_group, "matchType": "EXACT"},
    }.items():
        monkeypatch.setattr(
            asa_sync.asa_campaigns, f"list_negative_keywords_{scope}", AsyncMock(return_value=[negative]),
        )


async def _new_credential() -> ASACredential:
    async with async_session_factory() as session:
        user = User(email=f"{uuid.uuid4().hex}@asa.x", password_hash="x", name="Ads")
        session.add(user)
        await session.flush()
        credential = ASACredential(
            user_id=user.id, name="ads", client_id_ciphertext="c", team_id_ciphertext="t", key_id="k",
            private_key_ciphertext="p",
        )
        session.add(credential)
        await session.commit()
        return credential


async def _sync(credential: ASACredential) -> tuple[str, list[tuple[str, str]]]:
    async with async_session_factory() as session:
        op = await asa_sync.run_sync(session=session, credential_id=credential.id, user_id=credential.user_id)
        await session.commit()
        stored = await session.scalars(
            select(ASANegativeKeyword)
            .outerjoin(ASAAdGroup, ASANegativeKeyword.ad_group_id == ASAAdGroup.id)
            .join(ASACampaign, ASACampaign.id.in_([ASANegativeKeyword.campaign_id, ASAAdGroup.campaign_id]))
            .join(ASAOrg)
            .where(ASAOrg.credential_id == credential.id)
            .order_by(ASANegativeKeyword.asa_negative_keyword_id)
        )
        return op.status, [(n.scope, n.text) for n in stored]


def test_two_users_of_one_organization_each_keep_their_negatives_once(monkeypatch):
    _stub_apple(monkeypatch)

    async def go():
        await _ensure_schema()
        first, second = await _new_credential(), await _new_credential()
        _apple_has(monkeypatch, campaign="free", ad_group="game")
        runs = [await _sync(first), await _sync(second)]
        _apple_has(monkeypatch, campaign="free app", ad_group="game")
        return [*runs, await _sync(first), await _sync(second)]

    before = ("done", [("CAMPAIGN", "free"), ("AD_GROUP", "game")])
    after = ("done", [("CAMPAIGN", "free app"), ("AD_GROUP", "game")])
    assert run_async(go()) == [before, before, after, after]


def test_adding_a_negative_the_sync_already_stored_keeps_one_row(monkeypatch):
    owner, _ = run_async(_seed())
    monkeypatch.setattr(asa_app.ASAClient, "from_credential", AsyncMock(return_value=AsyncMock()))
    monkeypatch.setattr(
        asa_app.asa_campaigns, "add_negative_keywords_campaign",
        AsyncMock(return_value=[{"id": 1, "text": "a", "matchType": "EXACT"}, {"id": 5, "text": "new", "matchType": "BROAD"}]),
    )
    body = AddNegativeKeywordsRequest(
        scope="CAMPAIGN", scope_id=owner["campaign_id"], keywords=[{"text": "a", "match_type": "EXACT"}],
    )

    added = _call(asa_app.add_negative_keywords, owner, body=body)

    assert [(n.id == owner["negative_ids"][0], n.asa_negative_keyword_id, n.text) for n in added] == [
        (True, 1, "a"), (False, 5, "new"),
    ]
