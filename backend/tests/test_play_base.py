"""Google Play base (spec 029): key upload, ownership, sync, error mapping."""
from __future__ import annotations

import json
import uuid
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.v1._deps import play_http_exception
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.main import app as fastapi_app
from app.models.app import App
from app.models.play import PlayChange, PlayCredential
from app.models.user import User
from app.services.play import client as play_client
from app.services.play.errors import (
    PLAY_KEY_REJECTED_DETAIL,
    PlayAPIError,
    PlayNetworkError,
)
from tests._async_harness import run_async

PACKAGE = "com.example.demo"
EVIL_TOKEN_URI = "https://evil.example/token"

_rsa = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = _rsa.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
KEY_FILE = {
    "type": "service_account",
    "client_email": "bot@demo.iam.gserviceaccount.com",
    "private_key_id": "kid-1",
    "private_key": PEM,
    "token_uri": EVIL_TOKEN_URI,
}


class FakeGoogle:
    """Answers every request PlayClient makes and records it."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.token_response = httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        self.pages = [{"apps": [{"packageName": PACKAGE, "displayName": "Demo"}]}]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST":
            return self.token_response
        page = int(request.url.params.get("pageToken", 0))
        body = self.pages[page]
        if isinstance(body, httpx.Response):
            return body
        more = {"nextPageToken": str(page + 1)} if page + 1 < len(self.pages) else {}
        return httpx.Response(200, json={**body, **more})


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        play_client.httpx, "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(fake), **kw),
    )
    return fake


@pytest.fixture
def api():
    async def create() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    run_async(create())
    return TestClient(fastapi_app)


def _login() -> dict[str, str]:
    async def go() -> int:
        async with async_session_factory() as session:
            user = User(email=f"play-{uuid.uuid4().hex}@x.x", name="P",
                        password_hash=hash_password("xxxxxxxx"))
            session.add(user)
            await session.commit()
            return user.id

    return {"Authorization": f"Bearer {create_access_token({'sub': str(run_async(go()))})}"}


def _upload(api, auth, content: bytes | None = None, name: str = "main"):
    return api.post(
        "/api/v1/play/credentials", headers=auth, data={"name": name},
        files={"key_file": ("key.json", content or json.dumps(KEY_FILE).encode())},
    )


def test_upload_sync_and_rebind(api, google):
    auth = _login()
    created = _upload(api, auth)
    assert created.status_code == 201
    assert "private_key" not in created.text

    google.pages.append({"apps": [{"packageName": "com.example.second"}]})
    first = api.post("/api/v1/play/apps/sync", headers=auth).json()
    assert {a["name"] for a in first["apps"]} == {"Demo", "com.example.second"}

    # The same apps under a second key are rebound, not duplicated.
    second_id = _upload(api, auth).json()["id"]
    api.post("/api/v1/play/apps/sync", headers=auth)
    apps = api.get("/api/v1/play/apps", headers=auth).json()
    assert len(apps) == 2
    assert {a["play_credential_id"] for a in apps} == {second_id}

    # The uploaded token_uri is never contacted, and the assertion is signed by the key.
    assert {r.url.host for r in google.requests} == {
        "oauth2.googleapis.com", "playdeveloperreporting.googleapis.com",
    }
    token_call = next(r for r in google.requests if r.method == "POST")
    assertion = parse_qs(token_call.content.decode())["assertion"][0]
    claims = jwt.decode(
        assertion, _rsa.public_key(), algorithms=["RS256"],
        audience=play_client.GOOGLE_TOKEN_URL,
    )
    assert claims["iss"] == KEY_FILE["client_email"]


def test_private_key_is_encrypted_at_rest(api):
    credential_id = _upload(api, _login()).json()["id"]

    async def stored() -> str:
        async with async_session_factory() as session:
            return await session.scalar(
                select(PlayCredential.private_key_encrypted)
                .where(PlayCredential.id == credential_id)
            )

    assert "PRIVATE KEY" not in run_async(stored())


@pytest.mark.parametrize("content", [
    b"not json",
    b"[]",
    json.dumps({**KEY_FILE, "type": "authorized_user"}).encode(),
    json.dumps({**KEY_FILE, "private_key": "junk"}).encode(),
    json.dumps({**KEY_FILE, "client_email": None}).encode(),
    json.dumps({**KEY_FILE, "client_email": "a" * 256}).encode(),
])
def test_bad_key_files_are_refused(api, content):
    assert _upload(api, _login(), content).status_code == 400


def test_blank_name_is_refused(api):
    assert _upload(api, _login(), name="   ").status_code == 422


def test_other_users_and_apple_routes_cannot_reach_a_play_app(api, google):
    owner, stranger = _login(), _login()
    credential_id = _upload(api, owner).json()["id"]
    app_id = api.post("/api/v1/play/apps/sync", headers=owner).json()["apps"][0]["id"]

    assert api.get(f"/api/v1/play/apps/{app_id}", headers=owner).status_code == 200
    assert api.get(f"/api/v1/play/apps/{app_id}", headers=stranger).status_code == 404
    for method, path in (("POST", "/test"), ("DELETE", "")):
        url = f"/api/v1/play/credentials/{credential_id}{path}"
        assert api.request(method, url, headers=stranger).status_code == 404

    assert api.get(f"/api/v1/apps/{app_id}/subscriptions", headers=owner).status_code == 403
    assert api.get(f"/api/v1/apps/{app_id}", headers=owner).status_code == 403
    assert api.get("/api/v1/apps", headers=owner).json() == []


def test_rejected_key_is_reported_and_does_not_stop_the_sync(api, google):
    auth = _login()
    credential_id = _upload(api, auth).json()["id"]
    google.token_response = httpx.Response(400, json={"error": "invalid_grant"})

    sync = api.post("/api/v1/play/apps/sync", headers=auth)
    assert sync.status_code == 200
    assert sync.json()["errors"] == [f"main: {PLAY_KEY_REJECTED_DETAIL}"]
    test = api.post(f"/api/v1/play/credentials/{credential_id}/test", headers=auth).json()
    assert test == {"success": False, "message": PLAY_KEY_REJECTED_DETAIL, "apps_count": None}


@pytest.mark.parametrize("malformed", ["token", "page"])
def test_malformed_google_answer_does_not_stop_the_sync(api, google, malformed):
    auth = _login()
    _upload(api, auth)
    if malformed == "token":
        google.token_response = httpx.Response(200, json={})
    else:
        google.pages = [{"apps": None}]
    sync = api.post("/api/v1/play/apps/sync", headers=auth)
    assert sync.status_code == 200
    assert sync.json()["errors"] == ["main: Google Play API error 502"]


def test_app_without_a_package_name_is_skipped(api, google):
    auth = _login()
    _upload(api, auth)
    google.pages[0]["apps"].append({"displayName": "Draft"})
    sync = api.post("/api/v1/play/apps/sync", headers=auth).json()
    assert [a["bundle_id"] for a in sync["apps"]] == [PACKAGE]
    assert sync["errors"] == []


def test_google_403_keeps_googles_explanation(api, google):
    auth = _login()
    _upload(api, auth)
    google.pages = [httpx.Response(403, json={"error": {"message": "API is disabled"}})]
    errors = api.post("/api/v1/play/apps/sync", headers=auth).json()["errors"]
    assert errors == ["main: Google Play refused access: API is disabled"]


def test_google_auth_failures_never_become_our_401():
    assert play_http_exception(PlayAPIError(401, {})).status_code == 502
    assert play_http_exception(PlayAPIError(403, {})).status_code == 502
    network = play_http_exception(PlayNetworkError(OSError("secret-host")))
    assert network.status_code == 504
    assert "secret-host" not in network.detail


def test_delete_needs_the_app_count_and_removes_the_change_log(api, google):
    auth = _login()
    url = f"/api/v1/play/credentials/{_upload(api, auth).json()['id']}"
    app_id = api.post("/api/v1/play/apps/sync", headers=auth).json()["apps"][0]["id"]

    async def log_change() -> None:
        async with async_session_factory() as session:
            user_id = await session.scalar(
                select(PlayCredential.user_id)
                .join(App, App.play_credential_id == PlayCredential.id)
                .where(App.id == app_id)
            )
            session.add(PlayChange(
                user_id=user_id, app_id=app_id, kind="price", target="sku", before={}, after={},
            ))
            await session.commit()

    async def count_changes() -> int:
        async with async_session_factory() as session:
            return await session.scalar(
                select(func.count()).select_from(PlayChange).where(PlayChange.app_id == app_id)
            )

    run_async(log_change())
    assert api.delete(url, headers=auth).status_code == 409
    assert api.delete(f"{url}?confirm_app_count=1", headers=auth).status_code == 200
    assert api.get("/api/v1/play/apps", headers=auth).json() == []
    assert run_async(count_changes()) == 0
