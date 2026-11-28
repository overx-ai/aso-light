---
id: 027
title: "An Apple 401/403 is passed through and logs the user out"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/api/v1/listing.py, backend/app/api/v1/metadata.py
release:
---

# BUG 027 - An Apple 401/403 is passed through and logs the user out

> **TL;DR** — 27 sites in pricing.py (plus listing.py:44, metadata.py:794) raise `HTTPException(status_code=exc.status_code)` with Apple's status. A revoked or expired .p8 gives an Apple 401, the frontend treats it as our 401, refreshes, gets 401 again and logs the user out.

## Symptom
Revoke the .p8 key in App Store Connect, open Pricing: the user is logged out of aso-light instead of seeing a key error.

## Root cause
ASCAPIError status codes are forwarded unchanged (pricing.py:463 and siblings); frontend/src/lib/api.ts:69 logs out on a second 401.

## Fix
Added one shared mapper, `asc_http_exception(exc)`, in backend/app/api/v1/_deps.py (the API layer, so the service-layer `errors.py` stays free of FastAPI):
- Apple 401/403 → 502 with `ASC_KEY_REJECTED_DETAIL` ("App Store Connect rejected the API key. Re-upload your .p8 key.").
- 400/404/409/422/429 keep their status and Apple's message.
- `ASCNetworkError` keeps 504 with the fixed `ASC_UNREACHABLE_DETAIL`; its message carries the Python exception text, which never reaches a response.
- Everything else (5xx) → 502 with Apple's message.

All 27 `HTTPException(status_code=exc.status_code, detail=exc.message)` sites in backend/app/api/v1/pricing.py now `raise asc_http_exception(exc)`. Each one used `exc.message` as its detail, so nothing site-specific was lost.

listing.py:44 and metadata.py:794 were left alone. They map our own `ListingError` subclasses, whose statuses we pick (`ListingUpstreamError` is already 502), and never carry an Apple status. No other REST module forwards `ASCAPIError.status_code`.

## Regression test
backend/tests/test_asc_auth_error_mapping.py: `get_subscription_availability` with a fake pricing service that raises `ASCAPIError(401)` must raise a 502 whose detail mentions the .p8. Before the fix it raised 401 NOT_AUTHORIZED. The same file pins 400/429 passthrough, 5xx → 502, and the network 504 with no exception text.
