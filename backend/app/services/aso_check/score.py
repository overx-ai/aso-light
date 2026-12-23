"""The audit score of one country and the fixes that gain most there (spec 035).

Pure: ``service.py`` loads the inputs. The score is our own estimate, not Apple's.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.schemas.aso_check import CountryScoreOut, FixOut, ScorePart
from app.services.aso_check.audit import filler_words
from app.services.keyword_intel.packer import KEYWORD_SEPARATOR
from app.services.keyword_intel.tokenize import holds, terms, words
from app.services.keywords.tracked import CountryTerm
from app.services.keywords.visibility_score import visibility_score
from app.services.metadata.coloring import classify_keyword
from app.services.metadata.validation import FIELD_CHAR_LIMITS

PART_WEIGHTS: dict[ScorePart, int] = {"rankings": 40, "listing": 40, "competition": 20}
MAX_FIXES = 5
MAX_FIXES_PER_RULE = 3
KEYWORDS_LIMIT = FIELD_CHAR_LIMITS["keywords"]


@dataclass(frozen=True, slots=True)
class Listing:
    """The searched texts of one locale."""

    locale: str
    name: str | None = None
    subtitle: str | None = None
    keywords: str | None = None

    def covers(self, term: str) -> bool:
        return classify_keyword(term, self.name, self.subtitle, self.keywords) != "none"


@dataclass(slots=True)
class Market:
    """A store with the locales of the app that it reads. ``empty_locales`` could hold more
    keywords, the most useful first."""

    country: str
    name: str
    main: Listing
    others: list[Listing] = field(default_factory=list)
    empty_locales: list[str] = field(default_factory=list)
    terms: list[CountryTerm] = field(default_factory=list)


def _worth(term: CountryTerm) -> float:
    return (term.popularity or 0) * (1 - (term.difficulty or 0) / 100)


def _gain(found: Sequence[CountryTerm]) -> int:
    return round(sum(map(_worth, found)))


def _useful_keywords(listing: Listing, tracked: Sequence[CountryTerm]) -> list[str]:
    """The entries of the keyword field that add a word: no repeats, nothing from name or subtitle,
    and no filler word unless a tracked term needs it."""
    in_texts = terms(listing.name) + terms(listing.subtitle)
    needed = {word for term in tracked for word in terms(term.text)}
    seen = filler_words(listing.locale) - needed
    useful = []
    for entry in (listing.keywords or "").split(KEYWORD_SEPARATOR):
        new = {word for word in words(entry) if word not in seen and not holds(in_texts, terms(word))}
        if new:
            useful.append(entry.strip())
            seen = seen | new
    return useful


def _fill(
    listing: Listing, entries: list[str], missing: Sequence[CountryTerm],
) -> tuple[str, list[CountryTerm]]:
    """The keyword field with whole terms added while they fit, and the terms it covers then."""
    entries = list(entries)
    present = [*terms(listing.name), *terms(listing.subtitle), *terms(KEYWORD_SEPARATOR.join(entries))]
    covered = []
    for term in missing:
        # As the user spells them: words() would turn "Fußball" into "fussball" and "l'eau" into "l,eau".
        spelled = dict.fromkeys(term.text.replace(KEYWORD_SEPARATOR, " ").split())
        new = [word for word in spelled if not holds(present, terms(word))]
        if len(KEYWORD_SEPARATOR.join([*entries, *new])) <= KEYWORDS_LIMIT:
            entries += new
            present += [part for word in new for part in terms(word)]
            covered.append(term)
    return KEYWORD_SEPARATOR.join(entries), covered


def _names(found: Sequence[CountryTerm]) -> list[str]:
    return [term.text for term in found]


def _fixes(market: Market, missing: list[CountryTerm]) -> list[FixOut]:
    main = market.main
    fixes: list[FixOut] = []

    value, covered = _fill(main, _useful_keywords(main, market.terms), missing)
    if covered:
        fixes.append(FixOut(
            code="keyword-room", locale=main.locale, field="keywords", gain=_gain(covered),
            message=f"The keyword field of {main.locale} has room for {len(covered)} more tracked keyword(s).",
            suggestion="Replace the field with the text below. Repeats, spaces and filler words are already out.",
            value=value, terms=_names(covered),
        ))
    left = [term for term in missing if term not in covered]

    if left and market.empty_locales:
        extra = Listing(market.empty_locales[0])
        value, covered = _fill(extra, [], left)
        if covered:
            fixes.append(FixOut(
                code="extra-locale", locale=extra.locale, field="keywords", gain=_gain(covered),
                message=f"{market.name} also reads {extra.locale}, where you have no keywords yet.",
                suggestion=(
                    "Use only its keyword field for these, and translate the name and subtitle: people who "
                    "read this language see them. Stores that show this language get these keywords too. "
                    "Add the language first if the app does not have it."
                ),
                value=value, terms=_names(covered),
            ))
            left = [term for term in left if term not in covered]

    fixes += [
        FixOut(
            code="term-not-covered", locale=main.locale, field="keywords", gain=_gain([term]),
            message=f"'{term.text}' is searched in {market.name}, but no field contains it.",
            suggestion=f"Put it in place of a weaker keyword in {main.locale}, or into the subtitle.",
            terms=[term.text],
        )
        for term in left[:MAX_FIXES_PER_RULE]
    ]
    return sorted(fixes, key=lambda fix: -fix.gain)[:MAX_FIXES]


def _listing_part(market: Market, scored: list[CountryTerm], missing: list[CountryTerm]) -> int:
    main = market.main
    texts = {
        "name": main.name,
        "subtitle": main.subtitle,
        "keywords": KEYWORD_SEPARATOR.join(_useful_keywords(main, market.terms)),
    }
    used = sum(min(len(text or ""), FIELD_CHAR_LIMITS[name]) for name, text in texts.items())
    room = sum(FIELD_CHAR_LIMITS[name] for name in texts)
    shares = [used / room]
    if total := sum(term.popularity for term in scored):
        shares.append(1 - sum(term.popularity for term in missing) / total)
    return round(100 * sum(shares) / len(shares))


def _competition_part(scored: list[CountryTerm]) -> int | None:
    known = [term for term in scored if term.difficulty is not None]
    total = sum(term.popularity for term in known)
    if not total:
        return None
    return 100 - round(sum(term.popularity * term.difficulty for term in known) / total)


def evaluate(market: Market) -> CountryScoreOut:
    scored = [term for term in market.terms if term.popularity is not None]
    listings = [market.main, *market.others]
    missing = sorted(
        (
            term for term in scored
            # An emoji or a sign alone has no words, so no field can cover it.
            if terms(term.text) and not any(listing.covers(term.text) for listing in listings)
        ),
        key=lambda term: (-_worth(term), term.text),
    )
    parts: dict[ScorePart, int | None] = {
        "rankings": visibility_score((t.popularity, t.rank) for t in market.terms if t.checked),
        "listing": _listing_part(market, scored, missing),
        "competition": _competition_part(scored),
    }
    known = {part: value for part, value in parts.items() if value is not None}
    return CountryScoreOut(
        territory_code=market.country,
        name=market.name,
        score=round(
            sum(PART_WEIGHTS[part] * value for part, value in known.items())
            / sum(PART_WEIGHTS[part] for part in known)
        ),
        **parts,
        missing=[part for part in parts if part not in known],
        terms=len(market.terms),
        unchecked=len(market.terms) - len(scored),
        uncovered=len(missing),
        fixes=_fixes(market, [term for term in missing if _worth(term) > 0]),
    )
