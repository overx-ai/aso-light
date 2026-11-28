---
id: 027
title: "An Apple 401/403 is passed through and logs the user out"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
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
To do. Suggested: one shared helper mapping ASCAPIError to 502 (keep 404/409/422 if useful) with a "re-upload your .p8" message.

## Regression test
An ASC 401 surfaces as 502 from a pricing route.
