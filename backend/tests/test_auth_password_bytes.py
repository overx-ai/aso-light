"""bcrypt caps input at 72 *bytes*, not characters.

The schemas counted characters, so a 40-character Cyrillic password (80 UTF-8
bytes) passed validation and bcrypt 5 raised ``ValueError`` inside the route:
a 500 instead of a validation error the form can show.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.auth import router
from app.core.ratelimit import reset_rate_limit_state
from app.core.security import hash_password
from app.db.session import get_session

CYRILLIC_40 = "пароль" * 6 + "пару"


EXISTING_USER = SimpleNamespace(
    id=1, password_hash=hash_password("password-123"), is_active=True
)


def _client(user: object | None) -> TestClient:
    class _StubSession:
        async def execute(self, *_args, **_kwargs):
            return SimpleNamespace(scalar_one_or_none=lambda: user)

    async def _stub_session():
        yield _StubSession()

    reset_rate_limit_state()
    app = FastAPI()
    app.include_router(router, prefix="/auth")
    app.dependency_overrides[get_session] = _stub_session
    return TestClient(app, raise_server_exceptions=False)


# Login needs a stored user to reach bcrypt; register needs a free email.
@pytest.mark.parametrize(
    ("path", "extra", "user"),
    [("/auth/register", {"name": "X"}, None), ("/auth/login", {}, EXISTING_USER)],
)
def test_password_over_72_bytes_is_a_422(path: str, extra: dict, user: object) -> None:
    assert len(CYRILLIC_40) == 40 and len(CYRILLIC_40.encode()) == 80
    response = _client(user).post(
        path, json={"email": "cyr@example.com", "password": CYRILLIC_40, **extra}
    )
    assert response.status_code == 422
