---
id: 171
title: "A price tier sync goes on for hours while Apple is down"
status: open
priority: p2
created: 2026-12-24
updated: 2026-12-24
source: bug 164 review
repo: aso-light
files: backend/app/services/asc/price_point_cache.py, backend/app/services/asc/errors.py, backend/tests/test_sync_failures.py
release:
---

# BUG 171 - A price tier sync goes on for hours while Apple is down

> **TL;DR** — If Apple stops answering in the middle of "Sync Price Tiers", every remaining country is still tried, each with all its retries. That can take hours. Nothing is lost: loaded countries are saved, and the next sync continues. Until fixed: if the button spins far longer than the first sync took, reload the page and sync again later.

## Symptom

From reading the code, not reproduced. Apple goes down after some countries. Expected: the sync stops, says why, and counts the rest as failed. Actual: up to 203 countries each go through six retries with a timeout of 30 seconds.

## Root cause

`fetch_and_cache_all` starts one task per country and collects the errors at the end. The applies stop at an outage since [bug 154](154-price-writes-keep-trying-during-an-outage.md), the sync does not. Since [bug 164](164-cached-price-lists-are-never-loaded-again.md) a full load can happen every 30 days instead of once.

## Fix

After an error that `is_outage` recognises, skip the countries that have not started. Count them as failed and return the reason. The two or fewer reads already running may end.

## Regression test

Apple fails with 503 from the second country on: the rest is not asked for, is counted as failed, and the first country is stored.
