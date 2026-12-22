---
id: 069
title: "Cross-localization map lists en-US everywhere and uses locale codes Apple does not"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: audit
repo: aso-light
files: backend/app/services/keywords/cross_localization.py, backend/app/services/keyword_intel/free.py, backend/app/data/stopwords.py, frontend/src/components/keywords/CrossLocalizationMatrix.tsx, frontend/src/pages/KeywordsPage.tsx, docs/003-keyword-analysis.md
release:
---

# BUG 069 - Cross-localization map lists en-US everywhere and uses locale codes Apple does not

> **TL;DR** — The static map gives `en-US` to all 51 storefronts, while Apple's table gives `en-GB` nearly everywhere. It also uses `nl`, `ar` and `nb` instead of `nl-NL`, `ar-SA` and `no`, so those keywords are scored in the US store and packing uses the wrong fields.

## Symptom

`storefront_for_locale` returns `US` for `nl-NL`, `ar-SA`, `no`, `ca`, `hr`, `sk`. `get_indexed_locales_for_territory("DE")` returns `de-DE, en-US`; Apple lists German and English (U.K.).

## Root cause

The map came from community lists, not from Apple.

## Fix

- Replace the data with Apple's table, all storefronts, default language first: https://developer.apple.com/help/app-store-connect/reference/app-information/app-store-localizations/
- Take codes from Apple's locale-shortcodes page. This includes the newer Indian languages, Urdu and Slovenian: https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes
- Store it as `{territory: (locales…)}` and derive the current list shape from it, so callers do not change.
- Add an explicit `HOME_STOREFRONT` map for locales without a region, because "first locale of a storefront" no longer works once `en-GB` is the default: `vi→VN`, `uk→UA`, `el→GR`, `tr→TR`, `hr→HR`, `zh-Hant→TW`, `ms→MY`, `no→NO`, `sv→SE` and the rest.
- Frontend: derive the matrix columns from the API instead of `LOCALE_ORDER`.
- Correct the locale list in docs/003.

## Known limit

Apple's page says "supported languages"; it does not say the keyword field is indexed for each one. Keep that caveat in the docs.

## Regression test

Home storefront for each locale above; DE = `de-DE, en-GB`; GB = `en-GB`; JP = `ja, en-US`; US has 10 locales; every locale in the map resolves to a storefront that lists it.
