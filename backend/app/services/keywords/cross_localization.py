"""Which languages Apple lists for each App Store storefront.

Source: Apple's "App Store localizations" table and its locale shortcodes page, 2026-12-23.
https://developer.apple.com/help/app-store-connect/reference/app-information/app-store-localizations/
https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes

Apple calls these "supported languages". It does not say that the keyword field is indexed for each.
"""

from __future__ import annotations

from app.data.stopwords import language_of
from app.data.storefronts import DEFAULT_COUNTRY

CHINESE = "zh"

# Default language first, then Apple's order.
STOREFRONT_LOCALES: dict[str, tuple[str, ...]] = {
    "AF": ("en-GB",),
    "AL": ("en-GB",),
    "DZ": ("en-GB", "ar-SA", "fr-FR"),
    "AO": ("en-GB",),
    "AI": ("en-GB",),
    "AG": ("en-GB",),
    "AR": ("es-MX", "en-GB"),
    "AM": ("en-GB",),
    "AU": ("en-AU", "en-GB"),
    "AT": ("de-DE", "en-GB"),
    "AZ": ("en-GB",),
    "BS": ("en-GB",),
    "BH": ("en-GB", "ar-SA"),
    "BB": ("en-GB",),
    "BY": ("en-GB",),
    "BE": ("en-GB", "nl-NL", "fr-FR"),
    "BZ": ("en-GB", "es-MX"),
    "BJ": ("en-GB", "fr-FR"),
    "BM": ("en-GB",),
    "BT": ("en-GB",),
    "BO": ("es-MX", "en-GB"),
    "BA": ("en-GB", "hr"),
    "BW": ("en-GB",),
    "BR": ("pt-BR", "en-GB"),
    "VG": ("en-GB",),
    "BN": ("en-GB",),
    "BG": ("en-GB",),
    "BF": ("en-GB", "fr-FR"),
    "KH": ("en-GB", "fr-FR"),
    "CM": ("fr-FR", "en-GB"),
    "CA": ("en-CA", "fr-CA"),
    "CV": ("en-GB",),
    "KY": ("en-GB",),
    "TD": ("en-GB", "fr-FR"),
    "CL": ("es-MX", "en-GB"),
    "CN": ("zh-Hans", "en-GB"),
    "CO": ("es-MX", "en-GB"),
    "CD": ("en-GB", "fr-FR"),
    "CG": ("en-GB", "fr-FR"),
    "CR": ("es-MX", "en-GB"),
    "CI": ("fr-FR", "en-GB"),
    "HR": ("en-GB", "hr"),
    "CY": ("en-GB", "el", "tr"),
    "CZ": ("en-GB", "cs"),
    "DK": ("en-GB", "da"),
    "DM": ("en-GB",),
    "DO": ("es-MX", "en-GB"),
    "EC": ("es-MX", "en-GB"),
    "EG": ("en-GB", "ar-SA", "fr-FR"),
    "SV": ("es-MX", "en-GB"),
    "EE": ("en-GB",),
    "SZ": ("en-GB",),
    "FJ": ("en-GB",),
    "FI": ("en-GB", "fi"),
    "FR": ("fr-FR", "en-GB"),
    "GA": ("fr-FR", "en-GB"),
    "GM": ("en-GB",),
    "GE": ("en-GB",),
    "DE": ("de-DE", "en-GB"),
    "GH": ("en-GB",),
    "GR": ("en-GB", "el"),
    "GD": ("en-GB",),
    "GT": ("es-MX", "en-GB"),
    "GW": ("en-GB", "fr-FR"),
    "GY": ("en-GB", "fr-FR"),
    "HN": ("es-MX", "en-GB"),
    "HK": ("zh-Hant", "en-GB"),
    "HU": ("en-GB", "hu"),
    "IS": ("en-GB",),
    "IN": (
        "en-GB", "bn-BD", "gu-IN", "hi", "kn-IN", "ml-IN", "mr-IN", "or-IN", "pa-IN", "ta-IN",
        "te-IN", "ur-PK",
    ),
    "ID": ("en-GB", "id"),
    "IQ": ("en-GB", "ar-SA"),
    "IE": ("en-GB",),
    "IL": ("en-GB", "he"),
    "IT": ("it", "en-GB"),
    "JM": ("en-GB",),
    "JP": ("ja", "en-US"),
    "JO": ("en-GB", "ar-SA"),
    "KZ": ("en-GB",),
    "KE": ("en-GB",),
    "XK": ("en-GB",),
    "KW": ("en-GB", "ar-SA"),
    "KG": ("en-GB",),
    "LA": ("en-GB", "fr-FR"),
    "LV": ("en-GB",),
    "LB": ("en-GB", "ar-SA", "fr-FR"),
    "LR": ("en-GB",),
    "LY": ("en-GB", "ar-SA"),
    "LT": ("en-GB",),
    "LU": ("en-GB", "fr-FR", "de-DE"),
    "MO": ("zh-Hant", "en-GB"),
    "MG": ("en-GB", "fr-FR"),
    "MW": ("en-GB",),
    "MY": ("en-GB", "ms"),
    "MV": ("en-GB",),
    "ML": ("en-GB", "fr-FR"),
    "MT": ("en-GB",),
    "MR": ("en-GB", "ar-SA", "fr-FR"),
    "MU": ("en-GB", "fr-FR"),
    "MX": ("es-MX", "en-GB"),
    "FM": ("en-GB",),
    "MD": ("en-GB",),
    "MN": ("en-GB",),
    "ME": ("en-GB", "hr"),
    "MS": ("en-GB",),
    "MA": ("en-GB", "ar-SA", "fr-FR"),
    "MZ": ("en-GB",),
    "MM": ("en-GB",),
    "NA": ("en-GB",),
    "NR": ("en-GB",),
    "NP": ("en-GB",),
    "NL": ("nl-NL", "en-GB"),
    "NZ": ("en-AU", "en-GB"),
    "NI": ("es-MX", "en-GB"),
    "NE": ("en-GB", "fr-FR"),
    "NG": ("en-GB",),
    "MK": ("en-GB",),
    "NO": ("en-GB", "no"),
    "OM": ("en-GB", "ar-SA"),
    "PK": ("en-GB", "ur-PK"),
    "PW": ("en-GB",),
    "PA": ("es-MX", "en-GB"),
    "PG": ("en-GB",),
    "PY": ("es-MX", "en-GB"),
    "PE": ("es-MX", "en-GB"),
    "PH": ("en-GB",),
    "PL": ("en-GB", "pl"),
    "PT": ("pt-PT", "en-GB"),
    "QA": ("en-GB", "ar-SA"),
    "KR": ("ko", "en-GB"),
    "RO": ("en-GB", "ro"),
    "RU": ("ru", "en-GB", "uk"),
    "RW": ("en-GB", "fr-FR"),
    "ST": ("en-GB",),
    "SA": ("en-GB", "ar-SA"),
    "SN": ("en-GB", "fr-FR"),
    "RS": ("en-GB", "hr"),
    "SC": ("en-GB", "fr-FR"),
    "SL": ("en-GB",),
    "SG": ("en-GB", "zh-Hans"),
    "SK": ("en-GB", "sk"),
    "SI": ("en-GB", "sl-SI"),
    "SB": ("en-GB",),
    "ZA": ("en-GB",),
    "ES": ("es-ES", "ca", "en-GB"),
    "LK": ("en-GB",),
    "KN": ("en-GB",),
    "LC": ("en-GB",),
    "VC": ("en-GB",),
    "SR": ("en-GB", "nl-NL"),
    "SE": ("sv", "en-GB"),
    "CH": ("de-DE", "en-GB", "fr-FR", "it"),
    "TW": ("zh-Hant", "en-GB"),
    "TJ": ("en-GB",),
    "TZ": ("en-GB",),
    "TH": ("en-GB", "th"),
    "TO": ("en-GB",),
    "TT": ("en-GB", "fr-FR"),
    "TN": ("en-GB", "ar-SA", "fr-FR"),
    "TR": ("en-GB", "tr"),
    "TM": ("en-GB",),
    "TC": ("en-GB",),
    "UG": ("en-GB",),
    "UA": ("en-GB", "ru", "uk"),
    "AE": ("en-GB", "ar-SA"),
    "GB": ("en-GB",),
    "US": ("en-US", "ar-SA", "zh-Hans", "zh-Hant", "fr-FR", "ko", "pt-BR", "ru", "es-MX", "vi"),
    "UY": ("en-GB", "es-MX"),
    "UZ": ("en-GB",),
    "VU": ("en-GB", "fr-FR"),
    "VE": ("es-MX", "en-GB"),
    "VN": ("en-GB", "vi"),
    "YE": ("en-GB", "ar-SA"),
    "ZM": ("en-GB",),
    "ZW": ("en-GB",),
}

# Codes we used before Apple's; keyword rows stored with them still exist. The Search tab built the
# region-shaped ones from the country ("jp" -> "jp-JP").
LOCALE_ALIASES: dict[str, str] = {
    "ar": "ar-SA",
    "nb": "no",
    "nl": "nl-NL",
    "au-AU": "en-AU",
    "br-BR": "pt-BR",
    "ca-CA": "en-CA",
    "cn-CN": "zh-Hans",
    "gb-GB": "en-GB",
    "jp-JP": "ja",
    "kr-KR": "ko",
    "us-US": "en-US",
}

_CODE_BY_FOLDED: dict[str, str] = {
    code.lower(): code for locales in STOREFRONT_LOCALES.values() for code in locales
} | {old.lower(): code for old, code in LOCALE_ALIASES.items()}

# Only for locales whose region subtag does not name a storefront that lists them.
HOME_STOREFRONT: dict[str, str] = {
    "bn-BD": "IN",
    "ca": "ES",
    "cs": "CZ",
    "da": "DK",
    "el": "GR",
    "fi": "FI",
    "he": "IL",
    "hi": "IN",
    "hr": "HR",
    "hu": "HU",
    "id": "ID",
    "it": "IT",
    "ja": "JP",
    "ko": "KR",
    "ms": "MY",
    "no": "NO",
    "pl": "PL",
    "ro": "RO",
    "ru": "RU",
    "sk": "SK",
    "sv": "SE",
    "th": "TH",
    "tr": "TR",
    "uk": "UA",
    "vi": "VN",
    "zh-Hans": "CN",
    "zh-Hant": "TW",
}

CROSS_LOCALIZATION_DATA: list[dict] = [
    {"territory_code": territory, "locale": locale, "is_indexed": True}
    for territory, locales in STOREFRONT_LOCALES.items()
    for locale in locales
]


def canonical_locale(locale: str) -> str:
    """Apple's code for an old code or another spelling ("nl", "en_us"); unknown codes stay."""
    return _CODE_BY_FOLDED.get(locale.replace("_", "-").lower(), locale)


def same_language(first: str, second: str) -> bool:
    """Whether text for one locale serves the other without translation. Regional variants (pt-BR and
    pt-PT) do; Simplified and Traditional Chinese are different scripts, so they do not."""
    first, second = canonical_locale(first), canonical_locale(second)
    return first == second or language_of(first) == language_of(second) != CHINESE


def locale_spellings(locale: str) -> list[str]:
    """Every code a keyword of this locale may be stored under."""
    code = canonical_locale(locale)
    return [code, *(old for old, new in LOCALE_ALIASES.items() if new == code)]


def get_cross_localization_table() -> list[dict]:
    """Return the full cross-localization data."""
    return CROSS_LOCALIZATION_DATA


def get_indexed_locales_for_territory(territory_code: str) -> list[str]:
    """The locales Apple lists for a storefront, its default language first."""
    return list(STOREFRONT_LOCALES.get(territory_code, ()))


def get_territories_for_locale(locale: str) -> list[str]:
    """Every storefront that lists a locale."""
    code = canonical_locale(locale)
    return [territory for territory, locales in STOREFRONT_LOCALES.items() if code in locales]


def storefront_for_locale(locale: str) -> str:
    """The storefront a locale is primarily written for. A code Apple does not have falls back to
    its region ("de-AT"), then to the default storefront."""
    code = canonical_locale(locale)
    if code in HOME_STOREFRONT:
        return HOME_STOREFRONT[code]
    language, _, region = code.replace("_", "-").upper().rpartition("-")
    return region if language and region in STOREFRONT_LOCALES else DEFAULT_COUNTRY.upper()


def main_locale(territory_code: str) -> str | None:
    """The language a storefront is about: Turkish for Turkey, although Apple's default there is
    British English. Storefronts with no such language, or with several, keep Apple's default."""
    locales = STOREFRONT_LOCALES.get(territory_code)
    if not locales:
        return None
    own = [locale for locale in locales if storefront_for_locale(locale) == territory_code]
    return own[0] if len(own) == 1 else locales[0]
