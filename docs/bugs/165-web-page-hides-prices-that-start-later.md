---
id: 165
title: "The pricing page does not show a price that starts later, nor which countries an apply skipped"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 121 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/schemas/pricing.py, frontend/src/components/pricing/PriceMultiplierPanel.tsx, frontend/src/components/pricing/PriceGrid.tsx, frontend/src/types/index.ts, frontend/src/lib/resultToasts.ts
release:
---

# BUG 165 - The pricing page does not show a price that starts later

> **TL;DR** — If a country's only price at Apple starts later, the web page shows no current price and offers no force button. The apply then skips the country and only says "1 skipped". Until fixed, use `force` through the API or an AI agent.

## Symptom

From reading the code. A subscription's only German price starts in the future. The preview shows no current price, and the confirm window says that the limit cannot check such countries. The apply skips Germany when the new price is more than 50% away; the message gives a count, without the country or the date.

## Root cause

The preview knows only stored prices, and a sync stores none before the start date. The page never shows the `skipped_items` of the answer.

## Fix

- Show the countries and reasons from `skipped_items` after an apply, for subscriptions and in-app purchases.
- Offer to send the skipped countries again with `force`, or show the upcoming price and its date in the preview so that the existing force button appears.

- Show the "Not tried" line of [bug 154](154-price-writes-keep-trying-during-an-outage.md) always. The message lists only the first three errors (`MAX_LISTED_ERRORS` in `resultToasts.ts`), so it can be hidden.

## Regression test

The text built from an answer with a skipped country names the country and the reason.
