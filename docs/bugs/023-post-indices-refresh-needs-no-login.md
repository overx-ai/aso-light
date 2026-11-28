---
id: 023
title: "POST /indices/refresh needs no login"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: backend/app/api/v1/indices.py
release:
---

# BUG 023 - POST /indices/refresh needs no login

> **TL;DR** — `POST /api/v1/indices/refresh` has no `get_current_user` dependency, so anyone on the internet can trigger outbound PPP/BigMac/GDP fetches and DB writes on demand, a request-amplification and DoS lever.

## Symptom
An unauthenticated `curl -X POST /api/v1/indices/refresh` returns success and starts the refresh.

## Root cause
backend/app/api/v1/indices.py:59 declares the route without `Depends(get_current_user)`.

## Fix
`refresh_indices` (backend/app/api/v1/indices.py) now depends on `rate_limit("indices.refresh", per_min=INDEX_REFRESHES_PER_MIN)` from `app.core.ratelimit`, the same per-user limiter the keyword and niche routes use. It resolves `get_current_user` first, so an anonymous call is a 401 and a logged-in user gets at most 2 refreshes a minute (429 after that). The MCP `indices` refresh tool was already behind PAT auth.

## Regression test
backend/tests/test_indices_refresh_auth.py: a POST to `/indices/refresh` without a token returns 401 and the (faked) `IndexRefreshService` is never called. Before the fix it returned 200.
