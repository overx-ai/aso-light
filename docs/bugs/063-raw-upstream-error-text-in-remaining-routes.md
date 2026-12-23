---
id: 063
title: "Pricing, analytics, ASA and RevenueCat routes still show the upstream error text"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 060 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/api/v1/analytics.py, backend/app/api/v1/cpp.py, backend/app/api/v1/experiment.py, backend/app/api/v1/metadata.py, backend/app/api/v1/reviews.py, backend/app/api/v1/asa.py, backend/app/api/v1/asa_app.py, backend/app/api/v1/revenuecat.py, backend/app/mcp/tools/asa.py, backend/app/mcp/tools/experiment.py, backend/app/mcp/tools/reviews.py, backend/tests/test_asc_error_detail_everywhere.py
---

# BUG 063 - Pricing, analytics, ASA and RevenueCat routes still show the upstream error text

> **TL;DR** — Bug 060 fixed the three `f"ASC API error: {exc.message}"` sites; other routes still put `exc.message` in the response in other spellings, and six return a fixed `"ASC API error"` 502 with no key hint or 504. Route the ASC ones through `asc_http_exception` / `asc_error_detail`, decide the ASA and RevenueCat equivalents, and widen the guard test.

## Symptom

Line numbers as of 2026-12-02.

- **ASC, raw `exc.message` in the detail:** `api/v1/pricing.py:971, 1981, 2174, 2647, 2701`, `api/v1/analytics.py:40`, `api/v1/cpp.py:229`, `api/v1/experiment.py:102` (409 detail).
- **ASC, fixed `detail="ASC API error"` 502** — no "re-upload your .p8" hint on 401/403, no 504 on a network failure: `api/v1/metadata.py:265, 430, 444, 534, 596`, `api/v1/reviews.py:58` (documented at `docs/006-metadata-editor.md:105`).
- **Added by the bug 045 review (2026-12-22):** the `GET` of the subscription review screenshot maps nothing (a 500; the upload is fixed with bug 052); check the subscription clone preview too. `GET /apps/{id}/availability` answers every Apple failure, an outage included, with a fixed 502 "rejected" text that `test_aso_surface_fixes.py` pins. The IAP twins are fixed.
- **Added by the bug 113 review (2026-12-23):** `_wrap_asc` in `mcp/tools/reviews.py` drops the reason too, so a missing permission, an outage and a refused text look the same.
- **Apple Ads:** `api/v1/asa.py:99, 143`, `api/v1/asa_app.py:407, 481`, `mcp/tools/asa.py:157, 497, 561, 594`.
- **RevenueCat:** `api/v1/revenuecat.py:82, 254`.
- Stale docstring: `mcp/tools/experiment.py:69`.

A revoked `.p8` shows Apple's auth text instead of the key hint, and upstream wording reaches the user verbatim.

## Root cause

`asc_http_exception` / `asc_error_detail` were adopted per call site; the guard added by bug 060 only matches the literal `ASC API error: {exc.message`.

## Fix

ASC sites: `raise asc_http_exception(exc) from exc` (REST) / `asc_error_detail(exc)` (MCP). Apple Ads: `asa_error_detail` (`services/asa/errors.py`, added by bug 146, so far used only by the sync). RevenueCat has no shared helper — add one only if more than the status-to-text mapping is needed; otherwise a fixed detail per status class. Widen the guard to any `exc.message` inside an `HTTPException`/`ToolError` in `api/` and `mcp/`.

Decision for the owner, not part of this bug: the shared helper answers every Apple 403 with "re-upload your .p8", which is the wrong hint for a role-permission 403.

## Regression test

Extend `backend/tests/test_asc_error_detail_everywhere.py`.
