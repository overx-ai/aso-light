"""Pure-function listing audit: walk a metadata snapshot and emit a list of
issues to fix. What the tracked keywords say about it is in ``score.py``.

This module does NOT read or write the database directly — the route layer
loads the inputs and feeds them in. Keeps the rules unit-testable without
fixtures.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from app.data.stopwords import language_of, stopwords_for_locales
from app.models.metadata import AppMetadataLocalization
from app.services.keyword_intel.tokenize import SEARCH_MODIFIERS, holds, terms, words
from app.services.metadata.validation import FIELD_CHAR_LIMITS, is_valid_url

Severity = Literal["error", "warning", "info"]


@dataclass(frozen=True)
class Issue:
    severity: Severity
    locale: str | None  # None = global / cross-locale
    field: str | None
    code: str
    message: str
    suggestion: str | None = None


# A field is "underused" if it occupies < this fraction of its char limit.
# Underuse is informational, not a warning — short names can be intentional.
UNDERUSE_FRACTION = 0.5

_SPACES_AT_COMMA = re.compile(r"(?<=,)\s+|\s+(?=,)")


def _keyword_words(value: str | None) -> list[str]:
    """Single words: Apple combines them itself. Elision leftovers ("l" of "l'eau") are skipped."""
    return [w for w in words(value) if len(w) > 1 or not w.isascii()]


def _row_for(
    rows: Iterable[AppMetadataLocalization], kind: str, locale: str,
) -> AppMetadataLocalization | None:
    for r in rows:
        if r.kind == kind and r.locale == locale:
            return r
    return None


def audit(
    *,
    app_info: list[AppMetadataLocalization],
    versions: list[AppMetadataLocalization],
) -> list[Issue]:
    """Run every check of a single locale and return the flat issue list."""
    issues: list[Issue] = []
    locales = sorted({r.locale for r in (*app_info, *versions)})

    if not locales:
        return [
            Issue(
                severity="error",
                locale=None,
                field=None,
                code="no-snapshot",
                message="No metadata snapshot available — sync from ASC first.",
                suggestion="POST /apps/{id}/metadata/sync",
            ),
        ]

    issues.extend(_check_per_locale_fields(locales, app_info, versions))
    issues.extend(_check_url_validity(app_info, versions))
    issues.extend(_check_keyword_quality(versions, app_info))
    issues.extend(_check_cross_locale_url_consistency(app_info, versions))
    return issues


# ----------------------------------------------------------------------
# Per-locale field checks
# ----------------------------------------------------------------------


_REQUIRED_APP_INFO = ("name", "subtitle")
_REQUIRED_VERSION = ("description", "keywords")


def _check_per_locale_fields(
    locales: list[str],
    app_info: list[AppMetadataLocalization],
    versions: list[AppMetadataLocalization],
) -> list[Issue]:
    issues: list[Issue] = []
    for locale in locales:
        ai = _row_for(app_info, "app_info", locale)
        ver = _row_for(versions, "version", locale)

        for field in _REQUIRED_APP_INFO:
            value = getattr(ai, field, None) if ai else None
            issues.extend(_field_audit(locale, field, value))
        for field in _REQUIRED_VERSION:
            value = getattr(ver, field, None) if ver else None
            issues.extend(_field_audit(locale, field, value))

        # promotional_text is optional but worth a length check if present
        promo = getattr(ver, "promotional_text", None) if ver else None
        if promo:
            issues.extend(_field_audit(locale, "promotional_text", promo, optional=True))

    return issues


def _field_audit(
    locale: str, field: str, value: str | None, *, optional: bool = False,
) -> list[Issue]:
    out: list[Issue] = []
    limit = FIELD_CHAR_LIMITS.get(field)
    if limit is None:
        return out

    if not value:
        if not optional:
            out.append(
                Issue(
                    severity="error",
                    locale=locale,
                    field=field,
                    code="empty",
                    message=f"{field} is empty for {locale}.",
                    suggestion=(
                        "Use the metadata editor or 'Fix missing locales' to "
                        "translate from a source locale."
                    ),
                )
            )
        return out

    used = len(value)
    pct = used / limit
    if used > limit:
        out.append(
            Issue(
                severity="error",
                locale=locale,
                field=field,
                code="over-limit",
                message=(
                    f"{field} for {locale} is {used} chars; Apple's limit is {limit}."
                ),
                suggestion="Trim until under the cap; ASC will reject otherwise.",
            )
        )
    elif pct < UNDERUSE_FRACTION and field in {"keywords", "subtitle", "name"}:
        out.append(
            Issue(
                severity="info",
                locale=locale,
                field=field,
                code="underused",
                message=(
                    f"{field} for {locale} uses only {used}/{limit} chars — "
                    "you may be leaving discoverability on the table."
                ),
                suggestion=None,
            )
        )
    return out


# ----------------------------------------------------------------------
# URL validity
# ----------------------------------------------------------------------


def _check_url_validity(
    app_info: list[AppMetadataLocalization],
    versions: list[AppMetadataLocalization],
) -> list[Issue]:
    out: list[Issue] = []
    for r in app_info:
        if r.privacy_policy_url and not is_valid_url(r.privacy_policy_url):
            out.append(
                Issue(
                    severity="error",
                    locale=r.locale,
                    field="privacy_policy_url",
                    code="bad-url",
                    message=f"privacy_policy_url for {r.locale} is malformed.",
                )
            )
    for r in versions:
        for field in ("marketing_url", "support_url"):
            value = getattr(r, field, None)
            if value and not is_valid_url(value):
                out.append(
                    Issue(
                        severity="error",
                        locale=r.locale,
                        field=field,
                        code="bad-url",
                        message=f"{field} for {r.locale} is malformed.",
                    )
                )
    return out


# ----------------------------------------------------------------------
# Keyword quality
# ----------------------------------------------------------------------


def _check_keyword_quality(
    versions: list[AppMetadataLocalization],
    app_info: list[AppMetadataLocalization],
) -> list[Issue]:
    """Flag words that:
    - repeat within the keywords field itself, also across phrases
    - are already in name or subtitle (Apple already indexes those)
    - are filler, and spaces that use up characters
    """
    out: list[Issue] = []
    by_locale_ai = {r.locale: r for r in app_info}

    for ver in versions:
        counts = Counter(_keyword_words(ver.keywords))
        out.extend(_check_wasted_characters(ver.locale, ver.keywords or "", counts))
        for kw, n in counts.items():
            if n > 1:
                out.append(
                    Issue(
                        severity="warning",
                        locale=ver.locale,
                        field="keywords",
                        code="kw-duplicate",
                        message=(
                            f"Keyword '{kw}' appears {n}x in keywords for "
                            f"{ver.locale}."
                        ),
                        suggestion="Remove duplicates — Apple counts each only once.",
                    )
                )

        ai = by_locale_ai.get(ver.locale)
        if ai is None:
            continue
        already_indexed = terms(ai.name) + terms(ai.subtitle)
        for kw in counts:
            if holds(already_indexed, terms(kw)):
                out.append(
                    Issue(
                        severity="info",
                        locale=ver.locale,
                        field="keywords",
                        code="kw-redundant",
                        message=(
                            f"Keyword '{kw}' is already in name/subtitle for "
                            f"{ver.locale}; the keywords slot is being wasted."
                        ),
                        suggestion=(
                            "Drop it from the keywords field and use the slot "
                            "for a new term."
                        ),
                    )
                )
    return out


# ----------------------------------------------------------------------
# Cross-locale URL consistency
# ----------------------------------------------------------------------


def _check_cross_locale_url_consistency(
    app_info: list[AppMetadataLocalization],
    versions: list[AppMetadataLocalization],
) -> list[Issue]:
    out: list[Issue] = []

    # Privacy URL: should be set on every locale that has app_info
    pp_locales_with = {r.locale for r in app_info if r.privacy_policy_url}
    pp_locales_without = {
        r.locale for r in app_info if not r.privacy_policy_url
    }
    if pp_locales_with and pp_locales_without:
        for loc in sorted(pp_locales_without):
            out.append(
                Issue(
                    severity="warning",
                    locale=loc,
                    field="privacy_policy_url",
                    code="pp-missing-here",
                    message=(
                        f"privacy_policy_url is set on other locales but missing "
                        f"on {loc}."
                    ),
                    suggestion="Copy from any filled locale (URLs need no translation).",
                )
            )

    # Same idea for marketing/support URLs on the version side
    for field in ("marketing_url", "support_url"):
        with_set = {r.locale for r in versions if getattr(r, field, None)}
        without = {r.locale for r in versions if not getattr(r, field, None)}
        if with_set and without:
            for loc in sorted(without):
                out.append(
                    Issue(
                        severity="info",
                        locale=loc,
                        field=field,
                        code=f"{field}-missing-here",
                        message=(
                            f"{field} is set on other locales but missing on {loc}."
                        ),
                        suggestion="Copy from any filled locale.",
                    )
                )
    return out


# ----------------------------------------------------------------------
# Keyword space
# ----------------------------------------------------------------------


def filler_words(locale: str) -> frozenset[str]:
    """Words that bring no searches of their own in a keyword field."""
    english = SEARCH_MODIFIERS if language_of(locale) == "en" else frozenset()
    return stopwords_for_locales([locale]) | english


def _check_wasted_characters(locale: str, keywords: str, found: Collection[str]) -> list[Issue]:
    out: list[Issue] = []
    spaces = sum(map(len, _SPACES_AT_COMMA.findall(keywords)))
    if spaces:
        out.append(Issue(
            severity="info", locale=locale, field="keywords", code="kw-spaces",
            message=f"{spaces} spaces next to commas use up characters in keywords for {locale}.",
            suggestion="Separate keywords with a comma only.",
        ))
    if filler := sorted(filler_words(locale).intersection(found)):
        out.append(Issue(
            severity="info", locale=locale, field="keywords", code="kw-filler",
            message=f"Filler words in keywords for {locale}: {', '.join(filler)}.",
            suggestion="Use the space for other words, unless a keyword such as 'app lock' needs them.",
        ))
    return out


class _Texts(Protocol):
    locale: str
    name: str | None
    subtitle: str | None
    keywords: str | None


def repeated_between_locales(store: str, listings: Sequence[_Texts]) -> list[Issue]:
    """Keywords that a store reads twice, because an earlier one of its locales has them too."""
    out: list[Issue] = []
    first, *others = listings
    seen = {*words(first.name), *words(first.subtitle), *words(first.keywords)}
    for listing in others:
        found = list(dict.fromkeys(_keyword_words(listing.keywords)))
        if repeats := [word for word in found if word in seen]:
            out.append(Issue(
                severity="info", locale=listing.locale, field="keywords", code="kw-repeated-locale",
                message=(
                    f"{store} also reads {listing.locale}. Its keywords repeat words of another "
                    f"locale there: {', '.join(repeats)}."
                ),
                suggestion=(
                    f"If {listing.locale} matters to you only as extra space for {store}, use other "
                    "words. It is also the text for its own readers."
                ),
            ))
        seen.update(found, words(listing.name), words(listing.subtitle))
    return out
