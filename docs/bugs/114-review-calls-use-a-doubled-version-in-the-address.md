---
id: 114
title: "Review calls use an address with a doubled version"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 096 review
repo: aso-light
files: backend/app/services/asc/reviews.py, backend/tests/test_reviews.py
release:
---

# BUG 114 - Review calls use an address with a doubled version

> **TL;DR** — Reading, answering and deleting review replies used the address `/v1/v1/...`, so the Reviews page most likely never worked. The address is right now, and existing replies are requested too. Not tried against Apple: open the Reviews page once with your key.

## Symptom

The address is confirmed offline with the real client: `https://api.appstoreconnect.apple.com/v1/v1/apps/1/customerReviews`. The answer of the real Apple was not checked; a 404 is most likely. Expected on the Reviews page: the list. Probably actual: "ASC API error".

## Root cause

`ASCClient.BASE_URL` ends in `/v1`, and all five calls in `reviews.py` start their path with `/v1/` again. The tests miss it because their fake client expects exactly that text. This has been so since the feature was added.

A second fault was hidden behind it: `fields[customerReviews]` did not name `response`, so Apple would leave out the link between a review and its reply. Every review would look unanswered, and "Post reply" overwrites the reply that is public.

## Fix

- The paths no longer repeat the version. No other service has this fault.
- Both reads ask for `response` ([Apple's list of fields](https://developer.apple.com/documentation/appstoreconnectapi/get-v1-apps-_id_-customerreviews), read 2026-12-23).

## Regression test

`backend/tests/test_reviews.py`: with the real client on a fake transport, each call reaches the documented address and both reads ask for `response`. A guard test finds no path in `services/asc` that starts with `/v1/`.

**Not proven.** Apple's example shows no request with `include=response`. If Apple does not add the id of the reply then, reviews still look unanswered. Check it on a review that has a reply.
