---
id: 055
title: "Reviews list stops at 100 and ignores next_cursor"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: review 2026-12-02
repo: aso-light
files: frontend/src/lib/hooks.ts, frontend/src/pages/ReviewsPage.tsx, frontend/src/pages/ReviewsPage.test.tsx
---

# BUG 055 - Reviews list stops at 100 and ignores next_cursor

> **TL;DR** — The Reviews page showed only the newest 100 reviews, without a hint that there are more. A "Load more" button now loads older ones. Nothing to do.

## Symptom

An app with more than 100 reviews shows 100. With "Needs reply" on it is worse: the filter runs on the 100 that were loaded, so the page could say "No reviews match" although older reviews wait for a reply.

## Root cause

`useReviews` asked for `limit: 100` and nothing read the `next_cursor` of the answer.

## Fix

- `useReviews` is an infinite query that passes `next_cursor` on. A review that appears on two pages, because a new one was written in between, is shown once.
- `ReviewsPage` has "Load more" and says when older reviews are not loaded yet, also when none of the loaded ones match. A failed "Load more" keeps the list and shows the reason beside the button.

After a reply, every loaded page is asked for again: one request to Apple per 100 loaded reviews. "Load more" is disabled until that has succeeded; it would cancel the refresh and leave the old reply state in the list.

## Regression test

`frontend/src/pages/ReviewsPage.test.tsx`.
