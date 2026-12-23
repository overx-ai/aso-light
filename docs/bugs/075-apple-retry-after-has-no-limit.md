---
id: 075
title: "A large Retry-After from Apple blocks a request without limit"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 045 review
repo: aso-light
files: backend/app/services/retry_after.py, backend/app/services/asc/client.py, backend/app/services/revenuecat/client.py, backend/app/services/asa/client.py, backend/app/services/asa/errors.py, backend/tests/test_asc_client.py, backend/tests/test_revenuecat_client_shapes.py, backend/tests/test_asa_client.py
release:
---

# BUG 075 - A large Retry-After from Apple blocks a request without limit

> **TL;DR** — When Apple or RevenueCat asked for a long pause, a page or tool call hung for as long as they asked. The app now stops at once if the pause is longer than a minute, and says when to try again. Nothing to do.

## Symptom

Fake a 429 with `Retry-After: 3600`. Expected: a clear "rate limited, try again later" error within a reasonable time. Actual: the request sleeps for an hour.

The RevenueCat client has the same gap: up to 6 attempts, each waiting as long as the server asks (bug 062 review).

## Root cause

`_retry_after` returns the header value uncapped, and `_send` sleeps for it and sets the shared `_backoff_until`.

## Fix

- `services/retry_after.py` holds the limit (`MAX_RATE_LIMIT_WAIT_SECONDS`, 60) and reads the header for the App Store Connect, RevenueCat and Apple Ads clients.
- A longer pause raises the client's rate limit error at once, with the wait in the text for the first two. The other requests of the same page or tool call then fail without being sent, and a shorter answer that arrives late does not end the pause. A new page or tool call makes a new client, so it asks again.
- A pause of up to a minute is still waited out, up to five times (six for RevenueCat and Apple Ads).
- The Apple Ads client crashed on a `Retry-After` that is a date; it now uses its own delay. Google Play already waited 30 seconds at most.

## Regression test

`backend/tests/test_asc_client.py`, `test_revenuecat_client_shapes.py` and `test_asa_client.py`: a wait of an hour raises without sleeping or a second request; a short one is waited out.
