---
id: 074
title: "A successful Apple answer that is not JSON escapes as a raw 500"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 045 review
repo: aso-light
files: backend/app/services/asc/client.py, backend/app/services/asc/errors.py, backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/services/asc/availability.py, backend/app/services/pricing/intro_offers.py, backend/tests/test_asc_client.py, backend/tests/test_clone_post_retry.py
release:
---

# BUG 074 - A successful Apple answer that is not JSON escapes as a raw 500

> **TL;DR** — If Apple, or a proxy in between, reported success with a page instead of data, you got a bare server error. You now get a clear message. For a change it says that the change may be live, so check App Store Connect before you repeat it.

## Symptom

Fake a 200 with an HTML body on any read. Expected: a 502 with a fixed text. Actual: an unhandled `JSONDecodeError`. `except ASCAPIError` misses it, because it is a `ValueError`.

## Root cause

`_request` and `_get_all_pages` call `response.json()` unguarded. Only the IAP schedule read and the availability update handle it themselves.

## Fix

- `ASCClient` raises `ASCAnswerUnreadableError`, an `ASCAPIError` with status 502, for a success without a JSON object: HTML, a list or an empty body. The text differs for reads and changes; the body is only logged.
- `_retry_post_once` in `clone.py` never re-sends such a POST. A create still looks for the product Apple may have made.
- The callers that caught `ValueError` for this (IAP schedule, availability, free trials) no longer do.

## Regression test

- `backend/tests/test_asc_client.py`: a read, a change and a later page of a list.
- `backend/tests/test_clone_post_retry.py`: the POST is not sent again.
