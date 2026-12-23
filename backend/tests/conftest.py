"""Pytest bootstrap. ``tests/__init__.py`` isolates the process from the dev DB.

Backend tests that need to await application code should keep the pytest
test itself as a sync ``def`` and drive the coroutine via
``tests/_async_harness.py:run_async(...)``. That keeps async setup
consistent without relying on per-module ``pytest-asyncio`` markers or
event-loop fixtures.
"""

from tests import _TEST_DB_DIR  # noqa: F401  (read by test_conftest_db_isolation.py)
