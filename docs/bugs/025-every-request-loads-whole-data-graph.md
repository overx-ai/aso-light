---
id: 025
title: "Every request loads the user's whole data graph through selectin relationships"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: backend/app/models/user.py, backend/app/models/app.py, backend/app/models/keyword.py, backend/app/models/subscription.py, backend/app/models/iap.py
release:
---

# BUG 025 - Every request loads the user's whole data graph through selectin relationships

> **TL;DR** — All relationships are `lazy="selectin"`, so `load_active_user` (every REST call), the PAT verifier (every MCP call) and `_get_verified_app` load user → credentials → apps → keyword trackings → all ranking history plus every price row. Per-request cost grows with ranking history on every refresh.

## Symptom
Request latency and memory on any authenticated endpoint grow with the number of keyword ranking rows stored for the user.

## Root cause
models/user.py:27, app.py:42-57, keyword.py:32/56, subscription.py:27/49, iap.py:29 use selectin by default.

## Fix
To do. Suggested: default to `lazy="raise"`/`noload` and opt into `selectinload()` per query; at minimum drop selectin on `User.credentials`, `KeywordTracking.rankings` and `Keyword.trackings`.

## Regression test
Loading the current user issues no query against keyword_rankings.
