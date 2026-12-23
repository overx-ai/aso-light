"""Bug 117: importing anything from ``tests`` moves the process to a throwaway database."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REAL_DB = "sqlite+aiosqlite:////nonexistent/real.db"


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=60,
        env={**os.environ, "DATABASE_URL": REAL_DB},
    )


def test_a_script_outside_the_test_folder_gets_a_throwaway_database():
    done = _run("import tests._async_harness; from app.db.session import engine; print(engine.url)")

    assert done.returncode == 0, done.stderr
    assert "aso_light_pytest_" in done.stdout


def test_importing_the_app_first_is_refused():
    done = _run("import app.core.config; import tests._async_harness")

    assert done.returncode != 0
    assert "Import tests before app" in done.stderr
