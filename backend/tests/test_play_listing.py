"""Google Play store listing (spec 031): one-commit publish, rollback, conflicts, images."""
# ruff: noqa: F811  (the imported `api` fixture is shadowed by fixture params)

from __future__ import annotations

import hashlib

import httpx
import pytest
from fastmcp.exceptions import ToolError
from sqlalchemy import select

from app.api.v1.metadata import _TRANSLATABLE_FIELDS
from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.models.play import PlayChange
from app.schemas.metadata import BulkPreviewIn
from app.services.metadata.translate import (
    PLAY_FIELD_LIMITS,
    field_char_limit,
)
from app.services.metadata.validation import ALL_FIELDS, FIELD_CHAR_LIMITS
from app.services.play import client as play_client
from app.services.play.errors import PLAY_REVIEW_IN_PROGRESS_DETAIL
from app.services.play.listing import CHANGES_IN_REVIEW_BEHAVIOR
from tests._async_harness import run_async
from tests.test_play_base import PACKAGE, _login, _upload, api  # noqa: F401

EDIT_ID = "edit-1"
PNG = b"\x89PNG\r\n\x1a\n" + b"image-bytes"
UPLOAD_HOST = "androidpublisher.googleapis.com"


def _live(language: str, title: str) -> dict:
    return {
        "language": language,
        "title": title,
        "shortDescription": "s",
        "fullDescription": "f",
        "video": "",
    }


def _text(title: str, short: str = "s") -> dict:
    return {
        "title": title,
        "short_description": short,
        "full_description": "f",
        "video": "",
    }


class FakeEditsGoogle:
    """Google token, reporting and androidpublisher edits endpoints, recording every call."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.listings = [_live("en-US", "Old"), _live("fr-FR", "Ancien")]
        self.images: list[dict] = []
        self.fail_put_for: str | None = None
        self.commit_error: str | None = None

    def calls(self, method: str, suffix: str = "") -> list[httpx.Request]:
        return [
            r
            for r in self.requests
            if r.method == method and r.url.path.endswith(suffix)
        ]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path, method = request.url.host, request.url.path, request.method
        if host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if host == "playdeveloperreporting.googleapis.com":
            return httpx.Response(
                200, json={"apps": [{"packageName": PACKAGE, "displayName": "Demo"}]}
            )
        if path.endswith("/edits") and method == "POST":
            return httpx.Response(200, json={"id": EDIT_ID})
        if path.endswith(":commit"):
            if self.commit_error:
                return httpx.Response(
                    400, json={"error": {"message": self.commit_error}}
                )
            return httpx.Response(200, json={"id": EDIT_ID})
        if path.endswith(f"/edits/{EDIT_ID}") and method == "DELETE":
            return httpx.Response(204)
        if path.endswith("/details"):
            return httpx.Response(200, json={"defaultLanguage": "en-US"})
        if path.endswith("/listings"):
            return httpx.Response(200, json={"listings": self.listings})
        if "/listings/" in path and method == "PUT":
            if path.endswith(f"/{self.fail_put_for}"):
                return httpx.Response(
                    400, json={"error": {"message": "title too long"}}
                )
            return httpx.Response(200, json={})
        if "/listings/" in path and method == "GET":
            return httpx.Response(200, json={"images": self.images})
        if "/listings/" in path:
            return httpx.Response(200, json={})
        return httpx.Response(
            404, json={"error": {"message": f"unexpected {method} {path}"}}
        )


@pytest.fixture
def google(monkeypatch):
    fake = FakeEditsGoogle()
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        play_client.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(fake), **kw),
    )
    return fake


@pytest.fixture
def play_app(api, google):
    auth = _login()
    _upload(api, auth)
    app_id = api.post("/api/v1/play/apps/sync", headers=auth).json()["apps"][0]["id"]
    google.requests.clear()
    return api, auth, app_id


def _changes_for(app_id: int) -> list[PlayChange]:
    async def load() -> list[PlayChange]:
        async with async_session_factory() as session:
            return list(
                (
                    await session.scalars(
                        select(PlayChange).where(PlayChange.app_id == app_id)
                    )
                ).all()
            )

    return run_async(load())


def _two_locale_body(**extra) -> dict:
    return {
        "changes": [
            {"language": "en-US", "before": _text("Old"), "after": _text("New")},
            {"language": "fr-FR", "before": _text("Ancien"), "after": _text("Nouveau")},
        ],
        **extra,
    }


def test_two_locales_publish_in_one_commit_and_are_logged(play_app, google):
    api, auth, app_id = play_app
    response = api.put(
        f"/api/v1/play/apps/{app_id}/listing", headers=auth, json=_two_locale_body()
    )

    assert response.status_code == 200
    assert response.json() == {"languages": ["en-US", "fr-FR"], "sent_for_review": True}
    commits = google.calls("POST", ":commit")
    assert len(commits) == 1
    params = commits[0].url.params
    assert params["changesInReviewBehavior"] == CHANGES_IN_REVIEW_BEHAVIOR
    assert params["changesNotSentForReview"] == "false"
    assert len(google.calls("PUT")) == 2
    assert not google.calls("DELETE")
    (change,) = _changes_for(app_id)
    assert change.kind == "listing"
    assert change.before["fr-FR"]["title"] == "Ancien"
    assert change.after["fr-FR"]["title"] == "Nouveau"


def test_hold_sets_changes_not_sent_for_review(play_app, google):
    api, auth, app_id = play_app
    response = api.put(
        f"/api/v1/play/apps/{app_id}/listing",
        headers=auth,
        json=_two_locale_body(send_for_review=False),
    )

    assert response.json()["sent_for_review"] is False
    (commit,) = google.calls("POST", ":commit")
    assert commit.url.params["changesNotSentForReview"] == "true"
    assert commit.url.params["changesInReviewBehavior"] == CHANGES_IN_REVIEW_BEHAVIOR


def test_google_failure_midway_deletes_the_edit_and_commits_nothing(play_app, google):
    api, auth, app_id = play_app
    google.fail_put_for = "fr-FR"
    response = api.put(
        f"/api/v1/play/apps/{app_id}/listing", headers=auth, json=_two_locale_body()
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "title too long"
    assert not google.calls("POST", ":commit")
    assert len(google.calls("DELETE", f"/edits/{EDIT_ID}")) == 1
    (change,) = _changes_for(app_id)
    assert change.before["en-US"]["title"] == "Old"
    assert change.result == {"error": "title too long"}


def test_review_in_progress_is_423_not_the_reload_conflict(play_app, google):
    api, auth, app_id = play_app
    google.commit_error = "Changes are currently in review and cannot be modified."
    response = api.put(
        f"/api/v1/play/apps/{app_id}/listing", headers=auth, json=_two_locale_body()
    )

    assert response.status_code == 423
    assert response.json()["detail"] == PLAY_REVIEW_IN_PROGRESS_DETAIL
    assert len(google.calls("DELETE", f"/edits/{EDIT_ID}")) == 1
    (change,) = _changes_for(app_id)
    assert change.result == {"error": PLAY_REVIEW_IN_PROGRESS_DETAIL}


def test_video_that_is_not_a_url_is_422_before_google(play_app, google):
    api, auth, app_id = play_app
    body = _two_locale_body()
    body["changes"][0]["after"]["video"] = "javascript:alert(1)"
    response = api.put(f"/api/v1/play/apps/{app_id}/listing", headers=auth, json=body)

    assert response.status_code == 422
    assert not google.requests


def test_stale_before_is_a_409_and_nothing_is_committed(play_app, google):
    api, auth, app_id = play_app
    body = _two_locale_body()
    body["changes"][0]["before"] = _text("Edited elsewhere")
    response = api.put(f"/api/v1/play/apps/{app_id}/listing", headers=auth, json=body)

    assert response.status_code == 409
    assert "en-US" in response.json()["detail"]
    assert not google.calls("POST", ":commit")
    assert not google.calls("PUT")
    assert len(google.calls("DELETE", f"/edits/{EDIT_ID}")) == 1
    assert _changes_for(app_id) == []


def test_another_users_play_app_is_404(play_app, google):
    api, _, app_id = play_app
    response = api.get(f"/api/v1/play/apps/{app_id}/listing", headers=_login())

    assert response.status_code == 404
    assert not google.requests


def test_mcp_resolve_play_app_refuses_a_strangers_app(play_app, monkeypatch):
    _, _, app_id = play_app
    monkeypatch.setattr(mcp_context, "get_user_id", lambda: 10**9)

    async def resolve() -> None:
        async with async_session_factory() as session:
            await mcp_context.resolve_play_app(app_id, session)

    with pytest.raises(ToolError):
        run_async(resolve())


def _put_images(api, auth, app_id: int, files: list[bytes], **form):
    return api.put(
        f"/api/v1/play/apps/{app_id}/images/en-US/phoneScreenshots",
        headers=auth,
        files=[
            ("files", (f"{i}.png", content, "image/png"))
            for i, content in enumerate(files)
        ],
        data={k: str(v).lower() for k, v in form.items()},
    )


def test_images_matching_the_live_set_are_skipped(play_app, google):
    api, auth, app_id = play_app
    google.images = [{"id": "1", "url": "u", "sha256": hashlib.sha256(PNG).hexdigest()}]
    response = _put_images(api, auth, app_id, [PNG])

    assert response.json() == {"uploaded": 0, "skipped": True}
    assert not google.calls("POST", ":commit")
    assert not [
        r
        for r in google.requests
        if r.url.path.endswith("/phoneScreenshots") and r.method == "DELETE"
    ]
    assert _changes_for(app_id) == []


def test_changed_images_are_deleted_then_uploaded_to_the_upload_host(play_app, google):
    api, auth, app_id = play_app
    google.images = [{"id": "1", "url": "u", "sha256": "stale"}]
    other = PNG + b"2"
    response = _put_images(api, auth, app_id, [PNG, other], send_for_review=False)

    assert response.json() == {"uploaded": 2, "skipped": False}
    assert len(google.calls("DELETE", "/phoneScreenshots")) == 1
    uploads = [r for r in google.calls("POST", "/phoneScreenshots")]
    assert len(uploads) == 2
    assert all(r.url.path.startswith("/upload/androidpublisher/v3/") for r in uploads)
    assert all(
        r.url.host == UPLOAD_HOST and r.url.params["uploadType"] == "media"
        for r in uploads
    )
    assert uploads[0].content == PNG
    (commit,) = google.calls("POST", ":commit")
    assert commit.url.params["changesNotSentForReview"] == "true"
    (change,) = _changes_for(app_id)
    assert change.kind == "images"
    assert change.before["images"][0]["sha256"] == "stale"


def test_non_image_upload_is_422_before_any_edit_is_opened(play_app, google):
    api, auth, app_id = play_app
    response = _put_images(api, auth, app_id, [b"not an image"])

    assert response.status_code == 422
    assert not google.requests


def test_play_field_kinds_stay_out_of_the_apple_metadata_surface():
    for kind, limit in PLAY_FIELD_LIMITS.items():
        assert kind not in FIELD_CHAR_LIMITS
        assert kind not in ALL_FIELDS
        assert kind not in _TRANSLATABLE_FIELDS
        assert field_char_limit(kind) == limit
        with pytest.raises(ValueError):
            BulkPreviewIn(field=kind, value="x")
    assert field_char_limit("name") == FIELD_CHAR_LIMITS["name"]
