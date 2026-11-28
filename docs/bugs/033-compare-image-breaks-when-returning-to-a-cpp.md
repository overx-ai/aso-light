---
id: 033
title: "Compare image breaks when returning to a CPP"
status: fixed
priority: p2
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: frontend/src/lib/cpp-hooks.ts
release:
---

# BUG 033 - Compare image breaks when returning to a CPP

> **TL;DR** — `useCompareImage` caches an object URL for 5 minutes but revokes it on cleanup, so going back to a CPP serves a revoked URL that is still "fresh" and the image is broken.

## Symptom
Open CPP A, switch to B, switch back to A: the compare image is broken.

## Root cause
cpp-hooks.ts:230-250 revokes the cached URL in the effect cleanup.

## Fix
In `frontend/src/lib/cpp-hooks.ts` the query (now `compareImageQueryOptions`, shared by `useCompareImage`) caches the `Blob`. A component-level `useObjectUrl(blob)` effect creates the object URL for each consumer and revokes it on blob change or unmount, so a remount with cached data gets a fresh URL. `useCompareImage` still returns the query with `data` as the URL, so `Compare.tsx` is unchanged. It is `useState` + `useEffect` rather than `useMemo`: StrictMode's simulated remount would revoke a memoized URL and keep rendering it.

## Regression test
`frontend/src/lib/cpp-hooks.test.ts`: fetching through `compareImageQueryOptions` leaves the Blob itself in the query cache. Failed first with `expected 'blob:compare-1' to be Blob`, meaning the cache held a revocable URL. The frontend has no DOM renderer (no jsdom/testing-library), so the effect itself is not rendered in a test.
