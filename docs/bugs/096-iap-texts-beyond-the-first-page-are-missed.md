---
id: 096
title: "Texts of an in-app purchase with many languages may be read only in part"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/tests/test_iap_localization_paging.py
release:
---

# BUG 096 - Texts of an in-app purchase with many languages may be read only in part

> **TL;DR** — For an in-app purchase with many languages, the app may see only the first few texts. The others look missing, saving them fails, and a clone would copy only part of them. Check the languages of a cloned purchase in App Store Connect.

## Symptom

From reading the code and Apple's docs, not reproduced. Open the texts of a purchase with more languages than Apple includes by default. Expected: all. Possible: only the first ones, and a save sends the others as new, which Apple refuses.

## Root cause

`list_iap_localizations` reads the texts as `include=inAppPurchaseLocalizations` without `limit[inAppPurchaseLocalizations]`. Apple documents a maximum of 50 for it and does not state the default. The page of included records is not followed.

## Fix

Read Apple's own list, `GET /v2/inAppPurchases/{id}/inAppPurchaseLocalizations`, with `_get_all_pages` and `limit=200`. This is right whatever the default is. Check the other `include=` reads in the services for the same gap.

## Regression test

In `backend/tests/test_iap_localization_paging.py`: a fake Apple with two pages gives all texts, and a bulk save updates one from the second page instead of creating it.
