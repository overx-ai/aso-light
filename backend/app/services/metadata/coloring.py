"""Keyword-coverage classification for App Store metadata fields."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from app.models.metadata import AppMetadataLocalization
from app.schemas.metadata import KeywordCoverageItem
from app.services.keyword_intel.tokenize import holds, terms

KeywordPlacement = Literal["title", "subtitle", "keywords", "none", "missing_localized"]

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
    source_checked: bool = True,
) -> KeywordPlacement:
    """Determine where (if anywhere) `keyword` appears in the metadata.

    Precedence: title > subtitle > keywords > none. A field holds the keyword when it has
    all its words, in any order. ``keywords`` means that name, subtitle and keywords field
    hold them together: Apple combines single words across the three.

    With ``variant`` (the locale's chosen native term) the variant is matched
    too; ``missing_localized`` means neither is present while the source term
    ranks poorly there (``source_rank`` None = unranked). A term whose rank was
    never checked there is not called poor.
    """
    placement = _placement(keyword, name, subtitle, keywords_field)
    if placement != "none" or not variant:
        return placement
    placement = _placement(variant, name, subtitle, keywords_field)
    if placement != "none":
        return placement
    if source_checked and (source_rank is None or source_rank > POOR_RANK_THRESHOLD):
        return "missing_localized"
    return "none"


def _placement(
    keyword: str | None,
    name: str | None,
    subtitle: str | None,
    keywords_field: str | None,
) -> KeywordPlacement:
    needed = terms(keyword)
    if not needed:
        return "none"
    in_name, in_subtitle = terms(name), terms(subtitle)
    if holds(in_name, needed):
        return "title"
    if holds(in_subtitle, needed):
        return "subtitle"
    if holds(in_name + in_subtitle + terms(keywords_field), needed):
        return "keywords"
    return "none"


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
