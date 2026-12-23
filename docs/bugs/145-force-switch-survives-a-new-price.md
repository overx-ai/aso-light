---
id: 145
title: "The force switch of a territory stays on when its price changes again"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 050 review
repo: aso-light
files: frontend/src/components/pricing/useManualPrices.ts, frontend/src/components/pricing/PriceGrid.tsx, frontend/src/components/pricing/PriceMultiplierPanel.tsx, frontend/src/lib/formatPrice.ts, frontend/src/lib/manualPrices.ts, frontend/src/lib/manualPrices.test.ts
release:
---

# BUG 145 - The force switch of a territory stays on when its price changes again

> **TL;DR** — "Force" lets one price pass the 50% limit. If you then typed another price for that country, it was forced too, even a typo. A force now counts only for the price it was given for, and the confirmation names each forced country with its old and new price. Nothing to do.

## Symptom

Pricing: type a price for Germany that is 60% higher and force it. Then type one that is 900% higher. Expected: the row is skipped until it is forced again. Actual: it is still forced; the confirmation only counts forced territories and does not name them.

## Root cause

`forcedTerritories` holds territory codes, not the price they were forced for.

## Fix

- `useManualPrices` remembers the price point each territory was forced for. `forcedCodes` counts a territory as forced only while the table shows that price point and it is beyond the limit, so another price ends it, typed or from a new preview. An import, a clear and another product forget every force. Leaving the field unchanged keeps it. Going back to the forced price counts as forced again.
- The confirmation lists the forced territories with their current and new price.
- `formatPrice` moved from the price table to `lib/formatPrice.ts`, because both use it.

## Regression test

`frontend/src/lib/manualPrices.test.ts`: another price point or a price within the limit drops the force, the same one keeps it. The table and the confirmation were checked in a browser with a faked API.
