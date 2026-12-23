"""Bug 094: an app that is also on the Mac is edited through its iOS version only."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import encrypt_value, hash_password
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.metadata import AppMetadataLocalization
from app.models.user import User
from app.services.asc.cpp import ASCCustomProductPageService
from app.services.asc.screenshots import ASCVersionScreenshotService, VersionNotEditableError
from app.services.metadata.client import ASCMetadataService
from app.services.metadata.snapshot import MetadataSnapshotService, SnapshotResult
from tests._async_harness import run_async

EDITABLE = "PREPARE_FOR_SUBMISSION"
LIVE = "READY_FOR_SALE"


def _version(
    version_id: str, platform: str, state: str, day: int, state_key: str = "appStoreState",
) -> dict:
    return {"id": version_id, "attributes": {
        "platform": platform, state_key: state, "versionString": version_id,
        "createdDate": f"2026-01-{day:02}T00:00:00Z",
    }}


class _Client:
    """Answers like Apple, the state filter included."""

    def __init__(self, *versions: dict) -> None:
        self.versions = versions

    async def _get_all_pages(self, path: str, params: dict | None = None) -> list[dict]:
        if path.endswith("/appStoreVersions"):
            states = (params or {}).get("filter[appStoreState]")
            return [
                v for v in self.versions
                if not states or v["attributes"].get("appStoreState") in states.split(",")
            ]
        if path.endswith("/appStoreVersionLocalizations"):
            return [{"id": f"loc-{path.split('/')[2]}", "attributes": {"locale": "en-US"}}]
        return []


async def _sync(*clients: _Client) -> tuple[SnapshotResult, str | None, list[str]]:
    """Sync one app against each client in turn: last result, version id, parents of its texts."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"platform-{suffix}@x.x", password_hash=hash_password("xxxxxxxx"), name="P")
        session.add(user)
        await session.flush()
        cred = ASCCredential(
            user_id=user.id, name="asc", issuer_id="i", key_id="k",
            private_key_encrypted=encrypt_value("k"),
        )
        session.add(cred)
        await session.flush()
        app = App(credential_id=cred.id, asc_app_id="1", bundle_id="b", name="n", platform="ios")
        session.add(app)
        await session.flush()
        for client in clients:
            service = MetadataSnapshotService(ASCMetadataService(client), session)
            result = await service.sync_app(app)
        state = await service._get_state_row(app.id)
        parents = await session.scalars(
            select(AppMetadataLocalization.asc_parent_id).where(
                AppMetadataLocalization.app_id == app.id, AppMetadataLocalization.kind == "version",
            )
        )
        return result, state.editable_version_id, list(parents)


def test_a_newer_mac_version_loses_to_the_ios_one():
    client = _Client(_version("ios", "IOS", EDITABLE, 1), _version("mac", "MAC_OS", EDITABLE, 2))
    assert run_async(_sync(client))[1] == "ios"
    screenshots = ASCVersionScreenshotService(client)
    assert run_async(screenshots.resolve_editable_version("1")).id == "ios"


@pytest.mark.parametrize(
    ("state_key", "live"),
    [("appStoreState", LIVE), ("appVersionState", "READY_FOR_DISTRIBUTION")],
)
def test_a_live_ios_version_never_falls_through_to_an_editable_mac_one(state_key, live):
    client = _Client(
        _version("mac", "MAC_OS", EDITABLE, 2), _version("ios", "IOS", live, 1, state_key),
    )
    result, version_id, _ = run_async(_sync(client))
    assert (version_id, result.editable_version_state) == ("ios", live)
    assert result.editable_fields == ["promotional_text"]
    with pytest.raises(VersionNotEditableError) as caught:
        run_async(ASCVersionScreenshotService(client).resolve_editable_version("1"))
    assert (caught.value.version_string, caught.value.state) == ("ios", live)


def test_the_comparison_reads_the_live_ios_page():
    client = _Client(_version("mac", "MAC_OS", LIVE, 2), _version("ios", "IOS", LIVE, 1))
    assert run_async(ASCCustomProductPageService(client).get_default_version_localization_id("1", "en-US")) == "loc-ios"


def test_a_mac_only_app_keeps_its_version():
    client = _Client(_version("old", "MAC_OS", LIVE, 1), _version("new", "MAC_OS", EDITABLE, 2))
    assert run_async(_sync(client))[1] == "new"
    assert run_async(ASCVersionScreenshotService(client).resolve_editable_version("1")).id == "new"


def test_an_ios_version_in_review_keeps_its_own_texts_and_drops_the_mac_ones():
    mac = _version("mac", "MAC_OS", EDITABLE, 2)
    in_review = _Client(mac, _version("ios", "IOS", "WAITING_FOR_REVIEW", 1))

    result, version_id, parents = run_async(_sync(_Client(mac), in_review))
    assert (version_id, result.editable_fields, parents) == (None, [], [])

    ios = _Client(_version("ios", "IOS", EDITABLE, 1))
    assert run_async(_sync(ios, in_review))[1:] == (None, ["ios"])
