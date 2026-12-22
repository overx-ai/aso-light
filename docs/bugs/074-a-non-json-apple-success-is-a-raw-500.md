---
id: 074
title: "A successful Apple answer that is not JSON escapes as a raw 500"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-22
source: bug 045 review
repo: aso-light
files: backend/app/services/asc/client.py, backend/app/services/asc/errors.py, backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/services/asc/availability.py, backend/tests/test_asc_client.py
release:
---

# BUG 074 - A successful Apple answer that is not JSON escapes as a raw 500

> **TL;DR** — When Apple, or a proxy in between, answers 200 with a body that is not JSON, `ASCClient` lets `JSONDecodeError` through. No caller expects it, so REST answers 500. For a write, the change may already be live.

## Symptom

Fake a 200 with an HTML body on any read. Expected: a 502 with a fixed text. Actual: an unhandled `JSONDecodeError`. `except ASCAPIError` misses it, because it is a `ValueError`.

## Root cause

`_request` and `_get_all_pages` call `response.json()` unguarded. Only the IAP schedule read and the availability update handle it themselves.

## Fix

Raise a dedicated `ASCAPIError` subclass from the client. **It must not be retried as a normal 5xx:** `_retry_post_once` in `clone.py` re-sends a POST on any status of 500 or more except `ASCNetworkError`, and this POST succeeded. Then review the `except ValueError` sites in `pricing.py` and `availability.py`.

## Regression test

`backend/tests/test_asc_client.py`: a 200 HTML body is the fixed 502 for a read, a page and a write; the clone does not re-send a POST that got one.
