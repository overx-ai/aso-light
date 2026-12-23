---
id: 145
title: "The force switch of a territory stays on when its price changes again"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 050 review
repo: aso-light
files: frontend/src/components/pricing/useManualPrices.ts, frontend/src/components/pricing/PriceGrid.tsx, frontend/src/lib/manualPrices.ts, frontend/src/lib/manualPrices.test.ts
release:
---

# BUG 145 - The force switch of a territory stays on when its price changes again

> **TL;DR** — "Force" lets one price pass the 50% limit. If you then type another price for that country, it is forced too, even a typo. Until fixed: read the "Forced overrides" warning in the confirmation before you apply.

## Symptom

Pricing: type a price for Germany that is 60% higher and force it. Then type one that is 900% higher. Expected: the row is skipped until it is forced again. Actual: it is still forced; the confirmation only counts forced territories and does not name them.

## Root cause

`forcedTerritories` holds territory codes, not the price they were forced for.

## Fix

Drop the force when the price point of the territory changes. Compare price points: the field sends its value again on leaving it, also unchanged. Name the forced territories with their prices in the confirmation.

## Regression test

`frontend/src/lib/manualPrices.test.ts`: another price point drops the force, the same one keeps it.
