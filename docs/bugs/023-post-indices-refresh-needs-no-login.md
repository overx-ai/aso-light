---
id: 023
title: "POST /indices/refresh needs no login"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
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
To do. Suggested: add `Depends(get_current_user)` and a rate limit.

## Regression test
The route returns 401 without a token.
