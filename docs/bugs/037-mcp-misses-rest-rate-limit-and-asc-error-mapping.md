---
id: 037
title: "MCP misses the REST fixes for the index-refresh rate limit and ASC error mapping"
status: fixed
priority: p2
created: 2026-11-29
updated: 2026-11-29
files: backend/app/api/v1/_deps.py, backend/app/mcp/context.py, backend/app/mcp/server.py, backend/app/core/ratelimit.py, backend/app/mcp/tools/indices.py, backend/app/mcp/tools/pricing.py, backend/app/mcp/tools/analytics.py, backend/app/mcp/tools/metadata.py, backend/app/mcp/tools/screenshots.py, backend/app/mcp/tools/availability.py
---

# BUG 037 - MCP misses REST-only fixes (023, 027)

> **TL;DR** — Bugs 023 and 027 were fixed in REST routes only, so MCP tools still refresh indices without a
> limit and show raw App Store Connect network text (`network error: ConnectTimeout: host:port`). Fix routes
> MCP through the same message function and rate-limit bucket as REST; a middleware catches what tools miss.

## Symptom

- MCP `indices_refresh` can be called in a loop; REST `POST /indices/refresh` allows 2 per minute per user.
- An MCP tool hitting an unreachable ASC returns `ASC error (504): network error: ConnectTimeout: …`;
  a revoked key returns Apple's 401 text with no "re-upload your .p8" hint. Tools without a catch
  (cpp, experiment, …) surface `str(exc)` through fastmcp.

## Root cause

MCP tools call services directly; the 023 limit is a FastAPI dependency and the 027 mapping is
`asc_http_exception` in `app/api/v1/_deps.py`, both on the REST side only.

## Fix

- `asc_error_detail(exc)` (now in `app/services/asc/errors.py`, moved by bug 038) is the one source of user-facing ASC text; REST
  `asc_http_exception` and the MCP catch sites (pricing, analytics, metadata, screenshots, availability) use it.
- `AscErrorMiddleware` (`app/mcp/context.py`) remaps fastmcp's wrapper `ToolError("Error calling tool 'x': …")`
  whose `__cause__` is an `ASCAPIError`; a tool's own `ToolError(...) from exc` passes through unchanged.
- `allow()` in `app/core/ratelimit.py` (was `_check_and_increment`) lets `indices_refresh` share the REST
  `INDEX_REFRESH_BUCKET` budget.

Out of scope, filed separately: bug 038 (clone service puts `str(exc)` into step details), bug 039
(availability catches a bare `ValueError`).

## Regression test

`backend/tests/test_mcp_rest_parity.py`: network/401/409 text at caught sites, the middleware on an uncaught
error and on a tool's own message, the middleware registered on the server, the third refresh in a minute refused.
