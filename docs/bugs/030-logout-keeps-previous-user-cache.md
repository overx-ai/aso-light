---
id: 030
title: "Logout keeps the previous user's cached data"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: frontend/src/lib/auth.tsx, frontend/src/components/Layout.tsx
release:
---

# BUG 030 - Logout keeps the previous user's cached data

> **TL;DR** — Logout clears tokens and navigates but never calls `queryClient.clear()`, and no query key includes the user, so on a shared browser the next account sees the previous user's app list and, for 5-minute staleTime queries, more.

## Symptom
Log out as user A, log in as user B: the dashboard first shows A's apps.

## Root cause
auth.tsx:78 / Layout.tsx:60 do not clear the query cache.

## Fix
To do. Suggested: clear the query cache in logout and login.

## Regression test
After logout the query cache is empty.
