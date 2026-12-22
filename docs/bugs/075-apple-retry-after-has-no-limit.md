---
id: 075
title: "A large Retry-After from Apple blocks a request without limit"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 045 review
repo: aso-light
files: backend/app/services/asc/client.py, backend/app/services/revenuecat/client.py, backend/tests/test_asc_client.py, backend/tests/test_revenuecat_client_shapes.py
release:
---

# BUG 075 - A large Retry-After from Apple blocks a request without limit

> **TL;DR** — On a rate limit the client sleeps for exactly the `Retry-After` value Apple sends, up to five times, and every request sharing the client waits too. A large value hangs the page or tool call with no message.

## Symptom

Fake a 429 with `Retry-After: 3600`. Expected: a clear "rate limited, try again later" error within a reasonable time. Actual: the request sleeps for an hour.

The RevenueCat client has the same gap: up to 6 attempts, each waiting as long as the server asks (bug 062 review).

## Root cause

`_retry_after` returns the header value uncapped, and `_send` sleeps for it and sets the shared `_backoff_until`.

## Fix

Give up at once with `ASCRateLimitError` when the value is above a named limit, and include the wait in the message. Shorter values keep today's behaviour.

## Regression test

`backend/tests/test_asc_client.py`: a value above the limit raises without sleeping; a small one is still honoured.
