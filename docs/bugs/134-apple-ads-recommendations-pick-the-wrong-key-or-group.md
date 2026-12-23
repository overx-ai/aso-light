---
id: 134
title: "Apple Ads keyword recommendations never load, and would pick the wrong key or ad group"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 125 review
repo: aso-light
files: backend/app/services/keyword_intel/asa_recommendations.py, backend/tests/test_asa_recommendations_owner.py
release:
---

# BUG 134 - Apple Ads keyword recommendations never load

> **TL;DR** — You never get Apple's keyword recommendations: the code fails before it asks Apple. Behind that, two keys or several organizations would go wrong too. The rest of the keyword refresh still works.

## Symptom

- From reading (bug 061 review): `async with await ASAClient.from_credential(...)` raises a `TypeError`, because `ASAClient` has no `__aenter__`. The source is skipped every time.
- Reproduced: a user with two Apple Ads keys refreshes the keyword data. Expected: recommendations. Actual: none, and `skipped_sources` shows "Multiple rows were found when one or none was required".
- Reproduced: if another user's campaign is linked to the app ([bug 126](126-ads-sync-links-campaigns-to-another-users-app.md)), its ad groups are asked for too. A refusal by Apple then stops the whole source.
- From reading the code: a key with several organizations asks for every campaign under one of them, picked without an order.

## Root cause

`asa_recommendations.py` looks up the key, the organization and the ad groups one by one: the key with `scalar_one_or_none()`, the organization with `limit(1)`, the ad groups by `app_id` only.

## Fix

First close the client with `try`/`finally: await client.aclose()`, like every other caller. Check the path `GET …/adgroups/{id}/recommendations/keywords` in Apple's documentation ([bug 151](151-apple-ads-sync-uses-paths-apple-does-not-document.md)). Then:

One select from ad group over campaign and organization to the key, for the keys of the app's owner and the app's Apple id. Ask Apple per key with the organization of each campaign.

## Regression test

Two keys, a key with two organizations, and another user's campaign linked to the app: Apple is asked for the owner's ad groups only, each with its own key and organization.
