"""Pytest bootstrap: isolate tests from the dev DB.

Test modules import ``async_session_factory``/``engine`` at module load,
which binds them to whatever ``DATABASE_URL`` resolves to at that moment.
This conftest runs before any test module is imported, so it can rewrite
the relevant env vars to point at a throwaway SQLite file.

Backend tests that need to await application code should keep the pytest
test itself as a sync ``def`` and drive the coroutine via
``tests/_async_harness.py:run_async(...)``. That keeps async setup
consistent without relying on per-module ``pytest-asyncio`` markers or
event-loop fixtures.


Why this matters: ``tests/test_asa_joins.py`` writes real ``ASCCredential``
rows with ``encrypt_value("k")`` as the .p8 placeholder. Without isolation,
those rows accumulate in the dev DB and crash any ASC-touching code path
(REST or MCP) that later tries to decrypt them as a private key.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

# Per-process directory: a fixed name let two concurrent runs delete each other's DB (bug 036).
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="aso_light_pytest_"))
atexit.register(shutil.rmtree, _TEST_DB_DIR, ignore_errors=True)
_TEST_DB_PATH = _TEST_DB_DIR / "test.db"

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB_PATH}"
# Throwaway secrets for the test process. These must satisfy the production
# fail-fast validators in app.core.config (>= 32 chars, not a placeholder, and
# a structurally valid Fernet key), so the full suite still constructs
# Settings() at import time.
os.environ.setdefault("SECRET_KEY", "test-secret-not-for-prod-0123456789abcdef")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-not-for-prod-0123456789abcdef")
os.environ.setdefault("FERNET_KEY", Fernet.generate_key().decode())
