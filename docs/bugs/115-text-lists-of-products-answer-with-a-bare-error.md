---
id: 115
title: "Several Pricing requests answer with a bare server error"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 096 review
repo: aso-light
files: backend/app/main.py, backend/app/api/v1/_deps.py, backend/tests/test_upstream_error_handlers.py
release:
---

# BUG 115 - Several Pricing requests answer with a bare server error

> **TL;DR** — When Apple refused or did not answer, subscriptions, in-app purchases and their texts showed only a general message. They now give the reason. Nothing to do.

## Symptom

From reading the code, not reproduced. Open the texts of a product with a rejected key. Expected: "App Store Connect rejected the API key …". Actual: a 500 without a reason. The MCP tools give the reason.

## Root cause

`list_subscription_localizations` and `list_iap_localizations` in `api/v1/pricing.py` do not catch `ASCAPIError`, and the app has no global handler for it. The same goes for `GET /apps/{id}/subscriptions`, `GET /apps/{id}/iaps` and the `GET` of the subscription `review-screenshot` (found in the bug 053 review).

## Fix

One handler for every route, see [bug 063](063-raw-upstream-error-text-in-remaining-routes.md).

Not confirmed: whether Apple answers `data: null` or 404 for a subscription without a review screenshot. If it is a 404, the Localizations tab shows an error where "No screenshot" belongs.

## Regression test

`backend/tests/test_upstream_error_handlers.py`, on the list of a subscription's texts.
