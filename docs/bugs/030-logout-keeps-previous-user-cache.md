---
id: 030
title: "Logout keeps the previous user's cached data"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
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
`AuthProvider` (`frontend/src/lib/auth.tsx`) takes the QueryClient via `useQueryClient()` (it sits inside `QueryClientProvider` in `main.tsx`) and calls `queryClient.clear()` in `logout` and in the shared `startSession` used by login and register, before the new user's tokens are stored. `Layout.tsx`'s `handleLogout` goes through `logout`, so it needed no change; the interceptor's forced logout in `api.ts` hard-reloads the page, which drops the cache anyway.

## Regression test
`frontend/src/lib/auth.test.tsx`: seeds the cache, renders `AuthProvider` (react-dom/server, no jsdom here), calls `logout()`, asserts the query cache is empty. Failed first with the seeded query still in the cache (length 1).
