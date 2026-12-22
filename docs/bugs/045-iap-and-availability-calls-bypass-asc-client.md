---
id: 045
title: "IAP v2 and availability calls bypass the ASC client's retry, backoff and error mapping"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-22
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/asc/availability.py, backend/tests/test_asc_raw_http_removed.py
---

# BUG 045 - IAP v2 and availability calls bypass the ASC client's retry, backoff and error mapping

> **TL;DR** — IAP v2 and availability methods call `httpx` directly, so they get no 429/5xx retry, no 401 token refresh, and a transport error escapes as a raw 500. Route them through `ASCClient._get/_post/_patch/_delete` with absolute URLs, the way `experiment.py` does.

## Symptom

Raw `http.get/post/patch/delete` at `services/asc/pricing.py:566-574, 755-764, 997-1028, 1071-1088, 1441-1444, 1482-1485, 1497-1500, 1517-1520` and `services/asc/availability.py:62-69, 88-89, 175-191`. `set_app_availability` patches territories concurrently and keeps only the first error.

## Root cause

These methods predate the client's support for absolute v2 URLs (`base_v2` in `experiment.py` is the supported
idiom), so each one took the bare `httpx` client from `_get_client()` and rebuilt part of the error handling by
hand. None of them had the retry loop. `set_app_availability` kept one `first_error` for all its concurrent
PATCHes and raised it, which hid both the other failures and the territories that had already changed.

## Fix

- **`services/asc/pricing.py`, `services/asc/availability.py`:** every raw call goes through
  `_get` / `_post` / `_patch` / `_delete` / `_get_all_pages`. The manual throttles and status checks and
  `_raise_for_asc_error` are gone. `client.py` is unchanged, so `create_iap` is still sent once on a 5xx or a
  timeout.
- **Price schedule read:** keeps bug 044's guarantees. A 200 body that is not JSON is the fixed 502 for the
  schedule, its pages and the price-point pages; the client itself lets the decode error through.
- **Review screenshot read:** `get_iap_review_screenshot` returned `None` on any Apple error, so a failed read
  looked like "no screenshot". It now raises; the REST read and the IAP clone preview map it with
  `asc_http_exception`.
- **Availability update:** `set_app_availability` returns the new snapshot and one reason per failed territory
  (`asc_error_detail` text). `PUT /apps/{id}/availability` and `availability_update` carry them in the additive
  `failed_territories: [{territory_code, territory_name, reason}]`; the Availability page shows a warning toast.
  - Every territory failed: still an error.
  - The read-back after the update fails: the expected state is returned, so the failures are not lost.
  - At most 4 PATCHes at once. After a network failure or a rate limit that outlasted the retries, the
    remaining territories are not sent and are reported with that reason.

## Regression test

`backend/tests/test_asc_raw_http_removed.py`, over a fake transport under a real `ASCClient`: a 429 then 200 on
three IAP v2 reads; a 401 refreshes the token once; a transport error is an `ASCNetworkError`; `create_iap` is
sent once on a 5xx or a timeout; a non-JSON schedule is the fixed 502; a partial availability update lists every
failed territory on REST and MCP, also when the read-back fails; an all-failed one is an error; an outage stops
the update; no module but `client.py` calls `_get_client()` or `_throttle()`. 15 of 19 failed before the fix. The
four that passed pin the non-JSON 502, the single POST on a 5xx and the all-failed error (REST and MCP).
