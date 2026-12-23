"""Keyword-coverage classification for App Store metadata fields."""
from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache
from typing import Literal

from app.models.metadata import AppMetadataLocalization
from app.schemas.metadata import KeywordCoverageItem
from app.services.keyword_intel.tokenize import words

KeywordPlacement = Literal["title", "subtitle", "keywords", "none", "missing_localized"]

# Hebrew, Arabic, Thai, Lao, Burmese, Khmer, kana, Han and Hangul: written without spaces, or with
# articles and particles attached to the word, so a term sits inside a longer run of letters.
_UNSPACED = re.compile(
    "[\u0590-\u06ff\u0750-\u077f\u0e00-\u0eff\u1000-\u109f\u1100-\u11ff\u1780-\u17ff\u3005-\u3007\u3040-\u30ff"
    "\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff]+"
)

# Beyond this rank (or unranked) a source term is not carrying the market on its own.
POOR_RANK_THRESHOLD = 50


def classify_keyword(
    keyword: str,
    name: str | None,
    subtitle: str | None,
    keywords_field: str | None,
    *,
    variant: str | None = None,
    source_rank: int | None = None,
) -> KeywordPlacement:
    """Determine where (if anywhere) `keyword` appears in the metadata.

    Precedence: title > subtitle > keywords > none. A field holds the keyword when it has
    all its words, in any order. ``keywords`` means that name, subtitle and keywords field
    hold them together: Apple combines single words across the three.

    With ``variant`` (the locale's chosen native term) the variant is matched
    too; ``missing_localized`` means neither is present while the source term
    ranks poorly there (``source_rank`` None = unranked).
    """
    placement = _placement(keyword, name, subtitle, keywords_field)
    if placement != "none" or not variant:
        return placement
    placement = _placement(variant, name, subtitle, keywords_field)
    if placement != "none":
        return placement
    if source_rank is None or source_rank > POOR_RANK_THRESHOLD:
        return "missing_localized"
    return "none"


def _placement(
    keyword: str | None,
    name: str | None,
    subtitle: str | None,
    keywords_field: str | None,
) -> KeywordPlacement:
    needed = _terms(keyword)
    if not needed:
        return "none"
    in_name, in_subtitle = _terms(name), _terms(subtitle)
    if _holds(in_name, needed):
        return "title"
    if _holds(in_subtitle, needed):
        return "subtitle"
    if _holds(in_name + in_subtitle + _terms(keywords_field), needed):
        return "keywords"
    return "none"


@lru_cache(maxsize=4096)
def _terms(text: str | None) -> tuple[str, ...]:
    """Words, with "Yogaヨガ" cut into "yoga" and "ヨガ"."""
    return tuple(words(_UNSPACED.sub(r" \g<0> ", text or "")))


def _holds(present: tuple[str, ...], needed: tuple[str, ...]) -> bool:
    return all(
        any(term in candidate for candidate in present) if _UNSPACED.match(term) else term in present
        for term in needed
    )


def fields_by_locale(
    rows: Iterable[AppMetadataLocalization],
) -> dict[str, dict[str, str | None]]:
    """``{locale: {"name", "subtitle", "keywords"}}`` from the app-info and version rows."""
    by_locale: dict[str, dict[str, str | None]] = {}
    for row in rows:
        bucket = by_locale.setdefault(row.locale, {"name": None, "subtitle": None, "keywords": None})
        if row.kind == "app_info":
            bucket["name"] = row.name
            bucket["subtitle"] = row.subtitle
        else:
            bucket["keywords"] = row.keywords
    return by_locale


def build_coverage_items(
    keyword_texts: Iterable[str],
    by_locale: dict[str, dict[str, str | None]],
) -> list[KeywordCoverageItem]:
    """Classify each distinct keyword against each locale's metadata.

    Tracking the same keyword text in N locales yields N tracking rows that
    share ``keyword.text``; coverage depends only on the distinct text (matching
    is case-insensitive), so texts are deduped case-insensitively here — keeping
    the first-seen display casing — to emit exactly one item per
    ``(text, locale)``. ``by_locale`` maps a locale to its
    ``{"name", "subtitle", "keywords"}`` fields.
    """
    seen: dict[str, str] = {}
    for text in keyword_texts:
        seen.setdefault(text.strip().lower(), text)

    items: list[KeywordCoverageItem] = []
    for text in seen.values():
        for locale, fields in by_locale.items():
            placement = classify_keyword(
                text,
                fields["name"],
                fields["subtitle"],
                fields["keywords"],
            )
            items.append(
                KeywordCoverageItem(
                    keyword=text,
                    locale=locale,
                    placement=placement,
                )
            )
    return items
