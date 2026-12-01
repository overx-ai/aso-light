---
id: 038
title: "Clone/swap step details carry raw ASC error text"
status: fixed
priority: p2
created: 2026-11-29
updated: 2026-12-01
files: backend/app/services/asc/clone.py, backend/app/services/asc/asset_sync.py, backend/app/services/metadata/bulk.py
---

# BUG 038 - Clone/swap step details carry raw ASC error text

> **TL;DR** — `app/services/asc/clone.py` builds `errors` and step `detail` with `str(exc)` (~25 sites), so
> REST clone and MCP swap tools return `network error: ConnectTimeout: host:port` or Apple's raw 401 text.
> Fixed at the source: `ASCNetworkError`'s message is now the fixed "could not be reached" text, and clone
> steps use `asc_error_detail(exc)`. Nothing to do.

## Symptom

A clone whose ASC call times out reports a step detail like `network error: ConnectTimeout: 10.0.0.5:443`.
Found by the bug 037 review.

## Root cause

The clone service turns caught `ASCAPIError`s into result strings with `str(exc)`, below the REST and MCP
error mappers, so neither can rewrite them.

## Fix

- `ASCNetworkError` (`app/services/asc/errors.py`) carries `ASC_UNREACHABLE_DETAIL` as its message and the
  original exception on `.cause`; `client.py` logs the cause once where it raises. This also closes the ~25
  REST/service sites that forward `exc.message`.
- `asc_error_detail()` and the two detail constants moved from `app/api/v1/_deps.py` to `errors.py`, so
  services can use them without importing the API layer.
- `clone.py` (30 sites, incl. the price-retry loop) and `asset_sync.py` use `asc_error_detail(exc)`, which
  also adds the "re-upload your .p8" text on Apple 401/403.

## Regression test

`backend/tests/test_clone_error_text.py`: network error message is fixed text with the cause kept; a failed
clone step carries the fixed text for a network error and the .p8 text for a 401, with no host.
