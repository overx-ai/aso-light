---
id: 061
title: "asa_assign_cpp cannot assign any page, and does not check whose page it is"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 048 review
repo: aso-light
files: backend/app/services/asa/cpp_ads.py, backend/app/services/asa/client.py, backend/app/services/asa/errors.py, backend/app/mcp/tools/asa.py, backend/tests/test_asa_cpp.py, backend/tests/test_asa_client.py
---

# BUG 061 - `asa_assign_cpp` cannot assign any page

> **TL;DR** — Assigning a custom product page to an Apple Ads ad group sent the page's id where Apple expects the id of a creative, so by Apple's documentation it could not work. It now creates the creative first and refuses a page of another app. Not tried against Apple: no Apple Ads key is stored.

## Symptom

- The tool passed any `cpp_id` on, also one of another app. That was the original report.
- Checked against [Apple's documentation](https://developer.apple.com/documentation/apple_ads/create-an-ad): `creativeId` is the integer id of a creative, and an ad has no `productPageId`. We sent the page's UUID in both. So no page was served, a foreign one neither.

## Root cause

The request was guessed (a TODO in the code said so), and the test asserted the guess.

## Fix

- `assign_cpp` reads the app's pages from Apple Ads (`GET /apps/{adamId}/product-pages`) and stops if the page is not among them. The app is the one of the campaign.
- It uses the page's creative, or creates it: Apple allows one per page and organization. Then it creates the ad.
- `get_all_pages` sends the selector as the body, as Apple documents for every `find` request. It was wrapped in `selector`, which only reports do. This changes all Apple Ads list requests.

The v5 API ends on 2027-01-26. Three more requests with undocumented paths are [bug 151](151-apple-ads-sync-uses-paths-apple-does-not-document.md).

## Regression test

`backend/tests/test_asa_cpp.py`: creative before ad, an existing creative is used, a foreign page is refused before any write. `test_asa_client.py`: the body of a `find` request.
