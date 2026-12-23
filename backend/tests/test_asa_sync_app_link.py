"""Bug 126: an Apple Ads sync links a campaign only to an app of the user who owns the key."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, update

from app.db.session import async_session_factory
from app.models.app import App
from app.models.asa import ASACampaign, ASAOrg
from app.models.credential import ASCCredential
from app.services.asa import sync as asa_sync
from tests._async_harness import run_async
from tests.test_app_analytics_upsert_dedupe import _ensure_schema
from tests.test_asa_negative_keyword_sync import _new_credential
from tests.test_asa_search_term_metrics import _stub_apple


async def _add_app(user_id: int, adam_id: str) -> int:
    async with async_session_factory() as session:
        key = ASCCredential(
            user_id=user_id, name="key", issuer_id="i", key_id="k", private_key_encrypted="p",
        )
        session.add(key)
        await session.flush()
        app = App(
            credential_id=key.id, asc_app_id=adam_id, bundle_id="app.demo", name="Demo", platform="IOS",
        )
        session.add(app)
        await session.commit()
        return app.id


@pytest.mark.parametrize("own_keys", [0, 1, 2], ids=["only-another-user", "both-users", "own-app-under-two-keys"])
def test_a_campaign_is_linked_to_an_app_of_the_syncing_user(monkeypatch, own_keys):
    adam_id = str(uuid.uuid4().int)[:12]
    _stub_apple(monkeypatch)

    async def _campaigns(client, *, org_id):
        return [{"id": 1, "adamId": adam_id, "name": "Demo"}]

    monkeypatch.setattr(asa_sync.asa_campaigns, "list_campaigns", _campaigns)

    async def go():
        await _ensure_schema()
        me, other = await _new_credential(), await _new_credential()
        foreign = await _add_app(other.user_id, adam_id)
        own = [await _add_app(me.user_id, adam_id) for _ in range(own_keys)]
        async with async_session_factory() as session:
            await asa_sync.run_sync(session=session, credential_id=me.id, user_id=me.user_id)
            # A link from before the fix: the next sync has to correct it.
            await session.execute(
                update(ASACampaign).where(ASACampaign.app_adam_id == adam_id).values(app_id=foreign)
            )
            op = await asa_sync.run_sync(session=session, credential_id=me.id, user_id=me.user_id)
            await session.commit()
            linked = await session.scalars(
                select(ASACampaign.app_id).join(ASAOrg).where(ASAOrg.credential_id == me.id)
            )
            return op.status, linked.all(), own

    status, linked, own = run_async(go())
    assert (status, linked) == ("done", [own[0] if own else None])
