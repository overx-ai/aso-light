---
id: 055
title: "Reviews list stops at 100 and ignores next_cursor"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: frontend/src/lib/hooks.ts, frontend/src/pages/ReviewsPage.tsx
---

# BUG 055 - Reviews list stops at 100 and ignores next_cursor

> **TL;DR** — `useReviews` hardcodes `limit: 100` and never reads `next_cursor`, so an app with more reviews shows only the first page with no hint that more exist.

## Symptom

`hooks.ts:2897` `limit: 100`; `types/index.ts:761` types `next_cursor`; nothing reads it.

## Root cause

Pagination was typed but not wired.

## Fix

`useInfiniteQuery` with `next_cursor` and a "Load more" button on `ReviewsPage`.

## Regression test

None beyond `tsc`.
