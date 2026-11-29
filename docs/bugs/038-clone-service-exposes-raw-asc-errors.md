---
id: 038
title: "Clone/swap step details carry raw ASC error text"
status: open
priority: p2
created: 2026-11-29
updated: 2026-11-29
files: backend/app/services/asc/clone.py, backend/app/services/asc/asset_sync.py, backend/app/services/metadata/bulk.py
---

# BUG 038 - Clone/swap step details carry raw ASC error text

> **TL;DR** — `app/services/asc/clone.py` builds `errors` and step `detail` with `str(exc)` (~25 sites), so
> REST clone and MCP swap tools return `network error: ConnectTimeout: host:port` or Apple's raw 401 text.
> Fix: format with `asc_error_detail(exc)`; check `asset_sync.py` and `metadata/bulk.py` for the same.

## Symptom

A clone whose ASC call times out reports a step detail like `network error: ConnectTimeout: 10.0.0.5:443`.
Found by the bug 037 review.

## Root cause

The clone service turns caught `ASCAPIError`s into result strings with `str(exc)`, below the REST and MCP
error mappers, so neither can rewrite them.

## Fix

## Regression test
