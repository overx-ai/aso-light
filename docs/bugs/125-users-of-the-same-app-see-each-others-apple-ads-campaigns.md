---
id: 125
title: "Users of the same app see each other's Apple Ads campaigns"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 108 review
repo: aso-light
files: backend/app/api/v1/asa_app.py, backend/app/mcp/tools/asa.py, backend/tests/test_asa_app_ownership.py
release:
---

# BUG 125 - Users of the same app see each other's Apple Ads campaigns

> **TL;DR** — If two users have the same app here, each sees the Apple Ads campaigns, budgets, keywords, bids and negative keywords that the other one synced. Only installs with several users and an Apple Ads key are affected.

## Symptom

The campaign list is reproduced, the rest is from reading the code. Users A and B both have the app; A syncs an Apple Ads key. Expected: B sees nothing. Actual: `GET /apps/{id}/asa/campaigns` gives B the campaigns of A, and the lists of ad groups, keywords and negative keywords open with their ids.

## Root cause

`asa_app.py` compares only the campaign's `app_adam_id` with the app's Apple id. The owner of the key behind the campaign (campaign, org, credential) is checked for writes only. The MCP tools check it.

## Fix

One helper that selects campaigns by app and by the owner of the key, used by every read route: campaigns, ad groups, keywords, negative keywords. An id of someone else answers 404, not 403, so that it cannot be probed.

## Regression test

With two users of the same app, each of the four routes gives the second user nothing or a 404, and the first user the full answer.
