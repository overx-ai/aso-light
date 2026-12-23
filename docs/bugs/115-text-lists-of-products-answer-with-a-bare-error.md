---
id: 115
title: "Several Pricing requests answer with a bare server error"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 096 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/tests/test_asc_auth_error_mapping.py
release:
---

# BUG 115 - Several Pricing requests answer with a bare server error

> **TL;DR** — If Apple refuses or does not answer while subscriptions, in-app purchases or their texts load, the page shows only a general message. Reload later, or test the key on the Credentials page.

## Symptom

From reading the code, not reproduced. Open the texts of a product with a rejected key. Expected: "App Store Connect rejected the API key …". Actual: a 500 without a reason. The MCP tools give the reason.

## Root cause

`list_subscription_localizations` and `list_iap_localizations` in `api/v1/pricing.py` do not catch `ASCAPIError`, and the app has no global handler for it. The same goes for `GET /apps/{id}/subscriptions`, `GET /apps/{id}/iaps` and the `GET` of the subscription `review-screenshot` (found in the bug 053 review).

## Fix

Raise `asc_http_exception(exc)`, as the other routes do. For the screenshot, check in Apple's documentation whether a subscription without one answers `data: null` or 404: a 404 has to mean "none", or a normal user sees an error. Look for more routes that call Apple without it, and fix them in the same go.

## Regression test

Both routes answer 502 with the fixed text when Apple answers 401.
