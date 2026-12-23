"""Refresh the local data of every App Store app once: uv run python -m app.jobs.daily_sync"""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select

from app.db.session import async_session_factory, engine
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.iap import InAppPurchase
from app.models.subscription import Subscription, SubscriptionGroup
from app.models.visibility import KeywordVisibilityWatch
from app.services.analytics import sync_app_analytics
from app.services.asc.client import ASCClient
from app.services.asc.errors import ASCAPIError, CredentialDecryptError, asc_error_detail
from app.services.keywords.itunes_search import ITunesSearchError
from app.services.keywords.throttle import set_itunes_interval
from app.services.keywords.tracker import MAX_FAILURES_IN_A_ROW, KeywordRankingTracker
from app.services.pricing.sync import sync_iap_prices, sync_subscription_prices
from app.services.visibility.poller import poll_watch

logger = logging.getLogger("app.jobs.daily_sync")

# Apple answers bursts of searches with a block of the whole IP address. Nobody waits for this
# job, so it keeps the only pace that is known to be safe.
SEARCH_INTERVAL_SECONDS = 3.5
MAX_REFUSALS_IN_A_ROW = 3
UNAUTHORIZED = 401


class DailySync:
    def __init__(self) -> None:
        self.failures = 0
        self._refusals = 0
        self._unusable_keys: set[int] = set()

    async def run(self) -> None:
        async with async_session_factory() as session:
            rows = await session.execute(
                select(App, ASCCredential)
                .join(ASCCredential, ASCCredential.id == App.credential_id)
                .order_by(ASCCredential.id, App.id)
            )
            apps = rows.tuples().all()
        for app, credential in apps:
            with self._isolated(f"app {app.id}"):
                await self._sync_app(app, credential)

    async def _sync_app(self, app: App, credential: ASCCredential) -> None:
        before = self.failures
        prices = analytics = 0
        with self._isolated(f"app {app.id} App Store Connect", credential):
            prices, analytics = await self._sync_from_connect(app, credential)
        ranks = await self._refresh_ranks(app)
        watches = await self._poll_watches(app)
        logger.info(
            "App %s (%s): %d prices, %d analytics rows, %d ranks, %d watches, %d failures",
            app.id, app.name, prices, analytics, ranks, watches, self.failures - before,
        )

    async def _sync_from_connect(self, app: App, credential: ASCCredential) -> tuple[int, int]:
        prices = analytics = 0
        if credential.id in self._unusable_keys:
            return prices, analytics
        try:
            client = ASCClient.from_credential(credential)
        except CredentialDecryptError as exc:
            self._unusable_keys.add(credential.id)
            self._fail(f"key {credential.id}", str(exc))
            return prices, analytics

        async with async_session_factory() as session:
            subscriptions = (await session.scalars(
                select(Subscription).join(SubscriptionGroup)
                .where(SubscriptionGroup.app_id == app.id).order_by(Subscription.id)
            )).all()
            iaps = (await session.scalars(
                select(InAppPurchase).where(InAppPurchase.app_id == app.id).order_by(InAppPurchase.id)
            )).all()
        products = [(sync_subscription_prices, s) for s in subscriptions]
        products += [(sync_iap_prices, i) for i in iaps]

        async with client:
            for sync, product in products:
                if credential.id in self._unusable_keys:
                    return prices, analytics
                with self._isolated(f"app {app.id} prices of {product.product_id}", credential):
                    async with async_session_factory() as session:
                        stored = await sync(session, client, product)
                        await session.commit()
                    prices += len(stored)
            if credential.id not in self._unusable_keys:
                with self._isolated(f"app {app.id} analytics", credential):
                    async with async_session_factory() as session:
                        analytics = (await sync_app_analytics(session, app=app, client=client))["rows"]
        return prices, analytics

    async def _refresh_ranks(self, app: App) -> int:
        ranks = 0
        while not self._search_blocked:
            result = None
            with self._isolated(f"app {app.id} keyword ranks"):
                async with async_session_factory() as session:
                    result = await KeywordRankingTracker(session).refresh_rankings(app.id)
                    await session.commit()
            if result is None:
                break
            ranks += result.recorded
            self._refusals = 0
            if result.failed:
                self._fail(f"app {app.id} keyword ranks", f"{result.failed} searches without an answer")
            if result.failed >= MAX_FAILURES_IN_A_ROW:
                self._refusals = MAX_REFUSALS_IN_A_ROW
            if not result.remaining:
                break
        return ranks

    async def _poll_watches(self, app: App) -> int:
        async with async_session_factory() as session:
            watch_ids = (await session.scalars(
                select(KeywordVisibilityWatch.id)
                .where(KeywordVisibilityWatch.app_id == app.id).order_by(KeywordVisibilityWatch.id)
            )).all()
        polled = 0
        for watch_id in watch_ids:
            if self._search_blocked:
                break
            with self._isolated(f"app {app.id} visibility watch {watch_id}"):
                async with async_session_factory() as session:
                    # Searches take hours in a large account: the watch can be gone by now.
                    if watch := await session.get(KeywordVisibilityWatch, watch_id):
                        await poll_watch(watch, session)
                        await session.commit()
                        polled += 1
                        self._refusals = 0
        return polled

    @property
    def _search_blocked(self) -> bool:
        return self._refusals >= MAX_REFUSALS_IN_A_ROW

    @contextmanager
    def _isolated(self, what: str, credential: ASCCredential | None = None) -> Iterator[None]:
        try:
            yield
        except ASCAPIError as exc:
            if credential and exc.status_code == UNAUTHORIZED:
                self._unusable_keys.add(credential.id)
            self._fail(what, asc_error_detail(exc))
        except ITunesSearchError as exc:
            self._refusals += 1
            self._fail(what, str(exc))
        except Exception:
            self.failures += 1
            logger.exception("%s failed", what)

    def _fail(self, what: str, reason: str) -> None:
        self.failures += 1
        logger.warning("%s failed: %s", what, reason)


async def main() -> int:
    """Exit code: 1 when anything failed."""
    set_itunes_interval(SEARCH_INTERVAL_SECONDS)
    job = DailySync()
    try:
        await job.run()
    finally:
        await engine.dispose()
    logger.info("Daily sync finished with %d failures", job.failures)
    return int(job.failures > 0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    logger.setLevel(logging.INFO)
    sys.exit(asyncio.run(main()))
