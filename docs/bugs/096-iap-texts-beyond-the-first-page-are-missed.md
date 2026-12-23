---
id: 096
title: "Texts of an in-app purchase with many languages may be read only in part"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/asc/screenshots.py, backend/tests/test_iap_localization_paging.py
release:
---

# BUG 096 - Texts of an in-app purchase with many languages may be read only in part

> **TL;DR** — For an in-app purchase with many languages, the app could see only the first texts: the others looked missing, saving them failed, and a clone copied only part. All are read now. Check the languages of purchases you cloned before.

## Symptom

Reproduced with a fake Apple that includes 10 texts; how many the real one includes is not documented. Open the texts of a purchase with more languages than Apple includes by default. Expected: all. Possible: only the first ones, and a save sends the others as new, which Apple refuses.

## Root cause

`list_iap_localizations` reads the texts as `include=inAppPurchaseLocalizations` without `limit[inAppPurchaseLocalizations]`. Apple documents a maximum of 50 for it and does not state the default. The page of included records is not followed.

## Fix

- The texts are read from Apple's own list, `GET /v2/inAppPurchases/{id}/inAppPurchaseLocalizations`, with all pages. The page, a bulk save, the clone and the ownership check all use it, in REST and MCP.
- The state of each text is read too, so a rejected one can be told apart. It was always empty for in-app purchases.
- The other `include=` reads were checked. Only screenshot sets include a list too. A set holds at most 10, and the request now asks for up to 50. The rest include single records or follow pages.

## Regression test

`backend/tests/test_iap_localization_paging.py`: a fake Apple that includes 10 of 12 texts and pages its list gives all 12, and a bulk save updates a text from the second page instead of creating it.
