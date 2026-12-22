---
id: 069
title: "Cross-localization map lists en-US everywhere and uses locale codes Apple does not"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: audit
repo: aso-light
files: backend/app/services/keywords/cross_localization.py, backend/app/services/keyword_intel/free.py, backend/app/data/stopwords.py, frontend/src/components/keywords/CrossLocalizationMatrix.tsx, frontend/src/pages/KeywordsPage.tsx, docs/003-keyword-analysis.md
release:
---

# BUG 069 - Cross-localization map lists en-US everywhere and uses locale codes Apple does not

> **TL;DR** — The map of languages per App Store country was wrong: US English everywhere, and codes Apple does not have for Dutch, Arabic and Norwegian, whose keywords were scored in the US store. It is now Apple's own table, 175 countries and 50 languages. If your app has only US English, consider adding `en-GB`: most countries list that one.

## Symptom

`storefront_for_locale` returns `US` for `nl-NL`, `ar-SA`, `no`, `ca`, `hr`, `sk`. `get_indexed_locales_for_territory("DE")` returns `de-DE, en-US`; Apple lists German and English (U.K.).

## Root cause

The map came from community lists, not from Apple. `storefront_for_locale` also took a locale's home from "the first
locale of a storefront", so a wrong code fell back to the US without a sign. The Search tab added codes that do not
exist (`gb-GB`, `jp-JP`), because it built the locale from the country.

## Fix

- Replace the data with Apple's table, all storefronts, default language first: https://developer.apple.com/help/app-store-connect/reference/app-information/app-store-localizations/
- Take codes from Apple's locale-shortcodes page. This includes the newer Indian languages, Urdu and Slovenian: https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes
- Store it as `{territory: (locales…)}` and derive the current list shape from it, so callers do not change.
- Add an explicit `HOME_STOREFRONT` map for locales without a region, because "first locale of a storefront" no longer works once `en-GB` is the default: `vi→VN`, `uk→UA`, `el→GR`, `tr→TR`, `hr→HR`, `zh-Hant→TW`, `ms→MY`, `no→NO`, `sv→SE` and the rest.
- Frontend: derive the matrix columns from the API instead of `LOCALE_ORDER`.
- Correct the locale list in docs/003.

Done as listed, and:

- Our old codes (`nl`, `ar`, `nb`, and the Search tab's `jp-JP`, `gb-GB` and so on) are aliases in every lookup. New
  keywords get Apple's code; stored rows stay.
- Simplified and Traditional Chinese count as different languages: text is translated between them, not copied.
- A variant is scored in the storefront and in the locale's home, no longer in an alphabetical neighbour.
- A default pack pays for the same locales as before, plus live `nl-NL`, `ar-SA` and `no`, which the old codes never
  matched. `warnings` names the others, and names a locale the app must add.
- The listing optimizer reads the language a storefront is about (`tr` in Turkey), else the app's own text in the same
  language (`en-US` for Germany when `en-GB` is missing); a listed locale wins, then `en-US`.
- Every locale dropdown offers Apple's 50 codes.

## Known limit

Apple's page says "supported languages"; it does not say the keyword field is indexed for each one. Keep that caveat in the docs.

## Regression test

Home storefront for each locale above; DE = `de-DE, en-GB`; GB = `en-GB`; JP = `ja, en-US`; US has 10 locales; every locale in the map resolves to a storefront that lists it.

`backend/tests/test_cross_localization.py`; it also covers old codes, stopwords, paid calls per pack and an app without
`en-GB`.
