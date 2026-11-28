"""Bug 023: ``POST /indices/refresh`` triggers outbound fetches and DB
writes, so it must refuse an anonymous caller."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import indices


def test_refresh_without_a_token_is_401_and_fetches_nothing(monkeypatch):
    calls: list[str] = []

    class _FakeRefreshService:
        def __init__(self, session) -> None:
            pass

        async def refresh_all(self) -> dict:
            calls.append("all")
            return {}

    monkeypatch.setattr(indices, "IndexRefreshService", _FakeRefreshService)
    api = FastAPI()
    api.include_router(indices.router, prefix="/indices")

    response = TestClient(api).post("/indices/refresh")

    assert response.status_code == 401
    assert calls == []
