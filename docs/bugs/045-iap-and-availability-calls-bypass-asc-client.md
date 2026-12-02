---
id: 045
title: "IAP v2 and availability calls bypass the ASC client's retry, backoff and error mapping"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/asc/availability.py, backend/tests/test_asc_raw_http_removed.py
---

# BUG 045 - IAP v2 and availability calls bypass the ASC client's retry, backoff and error mapping

> **TL;DR** — IAP v2 and availability methods call `httpx` directly, so they get no 429/5xx retry, no 401 token refresh, and a transport error escapes as a raw 500. Route them through `ASCClient._get/_post/_patch/_delete` with absolute URLs, the way `experiment.py` does.

## Symptom

Raw `http.get/post/patch/delete` at `services/asc/pricing.py:566-574, 755-764, 997-1028, 1071-1088, 1441-1444, 1482-1485, 1497-1500, 1517-1520` and `services/asc/availability.py:62-69, 88-89, 175-191`. `set_app_availability` patches territories concurrently and keeps only the first error.

## Root cause

These methods predate the client's support for absolute v2 URLs (`experiment.py:88,177,219` shows the supported idiom).

## Fix

- Replace every raw call with the client method and drop the manual status checks they made redundant.
- `set_app_availability` returns per-territory results instead of the first error.

## Regression test

`backend/tests/test_asc_raw_http_removed.py`: a 429 then 200 on an IAP v2 read succeeds; a transport error surfaces as `ASCNetworkError`; a partial availability update reports each failed territory.
