---
id: 063
title: "Pricing, analytics, ASA and RevenueCat routes still show the upstream error text"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 060 review
repo: aso-light
files: backend/app/main.py, backend/app/api/v1/, backend/app/mcp/context.py, backend/app/mcp/tools/, backend/app/services/revenuecat/, backend/app/services/asa/auth.py, backend/app/services/metadata/bulk.py, backend/app/services/keyword_intel/service.py, backend/tests/test_upstream_error_handlers.py, backend/tests/test_asc_error_detail_everywhere.py
---

# BUG 063 - Pricing, analytics, ASA and RevenueCat routes still show the upstream error text

> **TL;DR** — Some pages showed raw error text from Apple, Apple Ads or RevenueCat, or only "ASC API error". They now say what went wrong and what to do, for example to add a new key. Nothing to do.

## Symptom

- Raw text in the answer: applying prices, saving product texts, analytics, Apple Ads keys and negative keywords, everything in RevenueCat.
- "ASC API error" without a reason: Metadata, Reviews and their MCP tools. Availability called every failure "rejected", an outage too.
- A bare 500: routes that caught nothing ([bug 115](115-text-lists-of-products-answer-with-a-bare-error.md)), and Apple Ads routes when the key itself was refused.

## Root cause

Each route had to map the failure itself. The guard of bug 060 only looked for one spelling.

## Fix

- `UPSTREAM_HTTP_EXCEPTIONS` (`api/v1/_deps.py`) maps the errors of Apple, Apple Ads, RevenueCat, Google Play and iTunes to a status and a text. `main.py` registers it for every route, `AscErrorMiddleware` uses it for every MCP tool. Most hand-written handlers are gone; the raw text goes to the log.
- `str(RevenueCatAPIError)` is now the text for users: a rejected key, no answer, or RevenueCat's own explanation.
- Services with their own error lists use the same texts: changing one field in many languages, and the keyword sources. An outage while the Apple Ads token is fetched is an Apple Ads error too, no longer a bare 500.
- A route or tool with something to add, such as the Admin key for analytics, still catches the error itself.

Open question for the owner: Apple's 403 gets the text for a rejected key, although it can also mean a missing role.

## Regression test

- `backend/tests/test_upstream_error_handlers.py`: every upstream's failure, uncaught, through a real route and through MCP.
- `backend/tests/test_asc_error_detail_everywhere.py`: no handler or error helper in `api/` or `mcp/` uses a raw error text outside a log call.
