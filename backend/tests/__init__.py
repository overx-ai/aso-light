"""Every test process works on a throwaway SQLite file, never on the dev DB.

This lives in the package, not in ``conftest.py``: pytest loads a conftest only for files below
its folder, so a scratch test elsewhere that imported a test module ran ``drop_all`` on the dev DB
(bug 117). ``app.db.session`` binds its engine when it is imported, so this has to run first.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

if "app.core.config" in sys.modules:
    raise RuntimeError("Import tests before app: the app is already bound to its real database.")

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
