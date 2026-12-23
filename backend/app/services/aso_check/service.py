"""Loads what is stored about an app's listing and keywords and runs the audit. Makes no request."""

from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.market_weights import market_weight
from app.models.metadata import AppMetadataLocalization, AppMetadataState
from app.models.territory import Territory
from app.schemas.aso_check import AsoCheckOut, IssueOut, IssueSummary
from app.services.aso_check.audit import audit, repeated_between_locales
from app.services.aso_check.score import Listing, Market, evaluate
from app.services.keyword_intel.free import AUTO_PACK_LOCALES
from app.services.keywords.cross_localization import (
    STOREFRONT_LOCALES,
    get_indexed_locales_for_territory,
    main_locale,
    storefront_for_locale,
)
from app.services.keywords.tracked import CountryTerm, country_terms
from app.services.metadata.coloring import fields_by_locale

# The new text of an extra locale also replaces what other stores show their readers. A locale that
# is the main language of more stores than this (en-GB) is too much to give away for keywords.
MAX_STORES_OF_EXTRA_LOCALE = 25
_STORES_LED_BY = Counter(main_locale(country) for country in STOREFRONT_LOCALES)


def _is_extra_space(locale: str, country: str) -> bool:
    """Whether ``country`` may use the locale for its own keywords: never one that leads many stores,
    or a larger market (en-US for Japan)."""
    return (
        _STORES_LED_BY[locale] <= MAX_STORES_OF_EXTRA_LOCALE
        and market_weight(storefront_for_locale(locale)) <= market_weight(country)
    )


def _markets(
    listings: dict[str, Listing], tracked: dict[str, list[CountryTerm]], names: dict[str, str],
) -> list[Market]:
    locales_by_home: dict[str, list[str]] = defaultdict(list)
    for locale in sorted(listings):
        locales_by_home[storefront_for_locale(locale)].append(locale)
    markets = []
    for country, homes in locales_by_home.items():
        preferred = (main_locale(country), *AUTO_PACK_LOCALES.get(country, ()))
        main = next((locale for locale in preferred if locale in homes), homes[0])
        read = [locale for locale in get_indexed_locales_for_territory(country) if locale != main]
        markets.append(Market(
            country, names.get(country, country), main=listings[main],
            others=[listings[locale] for locale in read if locale in listings],
            empty_locales=[
                locale for locale in AUTO_PACK_LOCALES.get(country, read)
                if locale in read and _is_extra_space(locale, country)
                and not (locale in listings and listings[locale].keywords)
            ],
            terms=tracked.get(country, []),
        ))
    return markets


async def check_listing(session: AsyncSession, app_id: int) -> AsoCheckOut:
    rows = (await session.execute(
        select(AppMetadataLocalization).where(AppMetadataLocalization.app_id == app_id)
    )).scalars().all()
    editable = await session.scalar(
        select(AppMetadataState.editable_fields_json).where(AppMetadataState.app_id == app_id)
    )
    names = dict((await session.execute(select(Territory.code, Territory.name))).tuples().all())
    listings = {locale: Listing(locale, **texts) for locale, texts in fields_by_locale(rows).items()}
    markets = _markets(listings, await country_terms(session, app_id), names)

    issues = audit(
        app_info=[r for r in rows if r.kind == "app_info"],
        versions=[r for r in rows if r.kind == "version"],
    )
    for market in markets:
        spare = [listing for listing in market.others if _is_extra_space(listing.locale, market.country)]
        issues += repeated_between_locales(market.name, [market.main, *spare])
    severities = Counter(issue.severity for issue in issues)

    countries = sorted(
        map(evaluate, markets),
        key=lambda c: (-market_weight(c.territory_code), -c.terms, c.territory_code),
    )
    weights = [market_weight(country.territory_code) for country in countries]
    return AsoCheckOut(
        summary=IssueSummary(
            errors=severities["error"], warnings=severities["warning"], infos=severities["info"],
            locales_audited=len(listings),
        ),
        items=[IssueOut.model_validate(issue, from_attributes=True) for issue in issues],
        score=round(sum(w * c.score for w, c in zip(weights, countries)) / sum(weights)) if countries else None,
        keywords_editable="keywords" in (editable or []),
        countries=countries,
    )
