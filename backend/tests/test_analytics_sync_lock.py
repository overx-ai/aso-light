"""Bugs 141 and 143: which numbers an analytics sync stores, and when it writes them.

Apple's rules: https://developer.apple.com/documentation/analytics-reports/data-completeness-corrections
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.db.session import async_session_factory
from app.models.analytics import (
    ACCESS_ONE_TIME,
    ACCESS_ONGOING,
    AppAnalyticsDaily,
    AppAnalyticsReportRequest,
)
from app.models.user import User
from app.services import analytics
from tests._async_harness import run_async
from tests.test_app_analytics_upsert_dedupe import _ensure_schema, _row, _seed_app, _segment

DAY, NEXT_DAY = (str(date.today() - timedelta(days=n)) for n in (3, 2))


@pytest.fixture
def apple(monkeypatch):
    """Serve ``instances`` (id → segments) as the engagement report; ``on_download`` runs first.

    An id is ``<access type>:<processing date>``.
    """

    class Apple:
        instances: dict[str, list[bytes]] = {}
        damaged: set[str] = set()
        without_url: set[str] = set()
        on_download: Callable[[str], Awaitable[None]] | None = None

    async def find_report(client, *, request_id, category, names):
        return {"id": request_id.split("-")[0]} if category == analytics.asc_analytics.CATEGORY_ENGAGEMENT else None

    async def list_instances(client, *, report_id):
        return [
            {"id": name, "attributes": {"processingDate": name.split(":")[1]}}
            for name in Apple.instances if name.startswith(f"{report_id}:")
        ]

    async def list_segments(client, *, instance_id):
        return [
            {"attributes": {
                "url": None if (url := f"{instance_id}/{i}") in Apple.without_url else url,
                "checksum": "0" * 32 if url in Apple.damaged else hashlib.md5(raw).hexdigest(),
            }}
            for i, raw in enumerate(Apple.instances[instance_id])
        ]

    async def download_segment(client, *, url):
        if Apple.on_download:
            await Apple.on_download(url)
        name, i = url.split("/")
        return Apple.instances[name][int(i)]

    for fake in (find_report, list_instances, list_segments, download_segment):
        monkeypatch.setattr(analytics.asc_analytics, fake.__name__, fake)
    return Apple


async def _enrolled_app():
    await _ensure_schema()
    async with async_session_factory() as session:
        app = await _seed_app(session)
        session.add_all(
            AppAnalyticsReportRequest(app_id=app.id, access_type=kind, asc_request_id=f"{name}-{app.id}")
            for name, kind in (("ongoing", ACCESS_ONGOING), ("once", ACCESS_ONE_TIME))
        )
        await session.commit()
        return app


async def _sync(app) -> None:
    async with async_session_factory() as session:
        await analytics.sync_app_analytics(session, app=app, client=None)


async def _impressions(app) -> dict[str, int]:
    async with async_session_factory() as session:
        rows = await session.execute(
            select(AppAnalyticsDaily.territory, func.sum(AppAnalyticsDaily.impressions))
            .where(AppAnalyticsDaily.app_id == app.id).group_by(AppAnalyticsDaily.territory)
        )
        return dict(rows.tuples().all())


FIRST, SECOND = f"ongoing:{NEXT_DAY}", f"ongoing:{date.today()}"


def test_another_save_works_during_a_download(apple):
    apple.instances = {
        FIRST: [_segment([_row(DAY, 5, 5)])],
        SECOND: [_segment([_row(NEXT_DAY, 7, 7, territory="DEU")]), _segment([_row(NEXT_DAY, 9, 9, territory="FRA")])],
    }

    async def go():
        app = await _enrolled_app()

        async def save_something(url: str) -> None:
            async with async_session_factory() as other:
                other.add(User(email=f"{app.id}-{url}@x.x", password_hash="x", name="Other"))
                await other.commit()

        apple.on_download = save_something
        await _sync(app)
        return await _impressions(app)

    assert run_async(go()) == {"USA": 5, "DEU": 7, "FRA": 9}


def test_a_row_split_over_two_segments_is_added_up(apple):
    apple.instances = {FIRST: [_segment([_row(DAY, 5, 4)]), _segment([_row(DAY, 7, 6)])]}

    async def go():
        app = await _enrolled_app()
        await _sync(app)
        await _sync(app)
        return await _impressions(app)

    assert run_async(go()) == {"USA": 12}


@pytest.mark.parametrize("names", [
    (SECOND, FIRST), (FIRST, SECOND), (SECOND, f"once:{NEXT_DAY}"),
], ids=["newest-listed-first", "newest-listed-last", "older-snapshot"])
def test_the_newest_instance_replaces_the_day(apple, names):
    segments = {
        SECOND: [_segment([_row(DAY, 9, 9)])],
        "older": [_segment([_row(DAY, 5, 5), _row(DAY, 2, 2, territory="DEU")])],
    }
    apple.instances = {name: segments.get(name, segments["older"]) for name in names}

    async def go():
        app = await _enrolled_app()
        await _sync(app)
        return await _impressions(app)

    assert run_async(go()) == {"USA": 9}


def test_a_day_that_was_stored_before_is_replaced_too(apple):
    async def go():
        app = await _enrolled_app()
        apple.instances = {FIRST: [_segment([_row(DAY, 5, 5), _row(DAY, 2, 2, territory="DEU")])]}
        await _sync(app)
        apple.instances = {SECOND: [_segment([_row(DAY, 9, 9)])]}
        await _sync(app)
        return await _impressions(app)

    assert run_async(go()) == {"USA": 9}


def test_a_damaged_segment_leaves_the_stored_numbers_of_its_instance(apple):
    async def go():
        app = await _enrolled_app()
        apple.instances = {SECOND: [_segment([_row(NEXT_DAY, 5, 5)]), _segment([_row(NEXT_DAY, 7, 7)])]}
        await _sync(app)
        apple.instances[FIRST] = [_segment([_row(DAY, 3, 3, territory="DEU")])]
        apple.damaged = {f"{SECOND}/1"}
        await _sync(app)
        return await _impressions(app)

    assert run_async(go()) == {"USA": 12, "DEU": 3}


@pytest.mark.parametrize("fault", ["damaged", "without_url"])
def test_an_older_instance_does_not_replace_a_day_of_an_unreadable_newer_one(apple, fault):
    async def go():
        app = await _enrolled_app()
        apple.instances = {
            SECOND: [_segment([_row(DAY, 9, 9)]), _segment([_row(DAY, 1, 1)])],
            FIRST: [_segment([_row(DAY, 5, 5)])],
        }
        await _sync(app)
        setattr(apple, fault, {f"{SECOND}/1"})
        await _sync(app)
        return await _impressions(app)

    assert run_async(go()) == {"USA": 10}
