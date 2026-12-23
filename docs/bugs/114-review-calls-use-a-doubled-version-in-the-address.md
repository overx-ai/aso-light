---
id: 114
title: "Review calls use an address with a doubled version"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 096 review
repo: aso-light
files: backend/app/services/asc/reviews.py, backend/tests/test_reviews.py
release:
---

# BUG 114 - Review calls use an address with a doubled version

> **TL;DR** — Reading, answering and deleting review replies most likely fails for every app, because the requests go to `/v1/v1/...`. Until fixed, answer reviews in App Store Connect.

## Symptom

The address is confirmed offline with the real client: `https://api.appstoreconnect.apple.com/v1/v1/apps/1/customerReviews`. The answer of the real Apple was not checked; a 404 is most likely. Expected on the Reviews page: the list. Probably actual: "ASC API error".

## Root cause

`ASCClient.BASE_URL` ends in `/v1`, and all five calls in `reviews.py` start their path with `/v1/` again. The tests miss it because their fake client expects exactly that text. This has been so since the feature was added.

## Fix

- Drop the `/v1` from the five paths. Do it together with [bug 113](113-update-reply-uses-a-request-apple-does-not-document.md).
- Check the paths in all other services the same way; none has this today.

## Regression test

With the real client on a fake transport: each review call asks for exactly one `/v1`. A guard test finds no path that starts with `/v1/` in `backend/app/services/asc`.
