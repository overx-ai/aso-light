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

> **TL;DR** — If two users had the same app here, each saw the Apple Ads campaigns, budgets, keywords and bids that the other one synced. Each user now sees only the data behind their own Apple Ads keys. Nothing to do.

## Symptom

Reproduced for all four routes. Users A and B both have the app; A syncs an Apple Ads key. Expected: B sees nothing. Actual: `GET /apps/{id}/asa/campaigns` gives B the campaigns of A, and the lists of ad groups, keywords and negative keywords open with their ids.

## Root cause

`asa_app.py` compares only the campaign's `app_adam_id` with the app's Apple id. The owner of the key behind the campaign (campaign, org, credential) is checked for writes only. The MCP tools check it.

## Fix

- One select, `_owned_campaigns(app, user_id)`, keeps only campaigns behind a key of the user. Every route in `asa_app.py` finds campaigns, ad groups and negative keywords through it.
- The writes use it too. They were refused before, but with a 403 that told that the id exists. Someone else's id and an unused one now get the same 404.

## Regression test

`backend/tests/test_asa_app_ownership.py`, two users with the same app: the campaign list gives each only their own; ad groups, keywords and both kinds of negative keywords open for the owner and are a 404 for the other one; adding and removing a negative keyword is a 404 too.
