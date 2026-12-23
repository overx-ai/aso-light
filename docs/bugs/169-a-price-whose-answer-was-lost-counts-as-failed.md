---
id: 169
title: "A price whose answer was lost is reported as failed, although Apple may have it"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 154 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_price_apply_outage.py
release:
---

# BUG 169 - A price whose answer was lost is reported as failed

> **TL;DR** — If the connection breaks while a subscription price is sent, the result says that it failed and to try again. Apple may have saved it. Until fixed, look at the named country in App Store Connect before you apply it again.

## Symptom

From reading the code. A price for Germany is sent and the answer times out. Expected: "not confirmed, check in App Store Connect". Actual: "Territory DE: App Store Connect could not be reached. Try again shortly.", and the price version stores it as failed.

## Root cause

The apply loops treat every `ASCAPIError` alike. The free trials already tell a refusal from a lost answer (`UNCONFIRMED_DETAIL` in `services/pricing/intro_offers.py`).

## Fix

After a timeout, a 5xx or an unreadable answer to the price write, say that it is not confirmed and has to be checked in App Store Connect.

## Regression test

REST and MCP: a timeout on the write is named as not confirmed, a 409 as failed.
