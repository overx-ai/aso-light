---
id: 151
title: "The Apple Ads sync asks for keywords at addresses Apple does not document"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 061
repo: aso-light
files: backend/app/services/asa/campaigns.py, backend/app/services/asa/cpp_ads.py, backend/app/services/asa/sync.py, backend/tests/test_asa_find_paths.py
release:
---

# BUG 151 - The Apple Ads sync asks for keywords at addresses Apple does not document

> **TL;DR** — By Apple's documentation, loading the keywords of an ad group cannot work, so an Apple Ads sync would never complete. Nobody is affected while no Apple Ads key is stored. The API behind it ends on 2027-01-26, so decide first: fix it, or move to the new API.

## Symptom

From comparing the code with Apple's documentation, not tried against Apple. Sync an account with one ad group. Expected: its keywords are stored. Actual, if Apple answers 404: the step for the organization fails, the sync is `partial` every time, and later campaigns are skipped.

## Root cause

Three `find` requests carry the ad group in the path. Apple documents them per campaign only:

| We send | Apple documents |
|---------|-----------------|
| `POST /campaigns/{c}/adgroups/{a}/targetingkeywords/find` | `POST /campaigns/{c}/adgroups/targetingkeywords/find` |
| `POST /campaigns/{c}/adgroups/{a}/negativekeywords/find` | `POST /campaigns/{c}/adgroups/negativekeywords/find` |
| `POST /campaigns/{c}/adgroups/{a}/ads/find` | `POST /campaigns/{c}/ads/find` |

## Fix

Ask once per campaign and sort the answer by `adGroupId`: fewer requests, and the documented paths. Check in Apple's documentation whether `adGroupId` can be a condition for the ads of one ad group.

Check two more in the documentation: the single `DELETE …/negativekeywords/{id}` in `campaigns.py` (there may only be a bulk delete), and the keyword recommendations of [bug 134](134-apple-ads-recommendations-pick-the-wrong-key-or-group.md).

Alternative: skip this and write the spec for the new Ads Platform API ([research](../016-apple-ads-platform-api-research.md), backlog B-046), because v5 ends on 2027-01-26.

## Regression test

A fake Apple that knows only the documented paths: a sync stores the keywords and negatives of two ad groups at the right one and ends as `done`.
