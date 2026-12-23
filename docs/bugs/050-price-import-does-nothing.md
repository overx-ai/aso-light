---
id: 050
title: "Price import reports success and discards the file's prices"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: review 2026-12-02
repo: aso-light
files: frontend/src/pages/PricingPage.tsx, frontend/src/lib/hooks.ts, frontend/src/components/pricing/
---

# BUG 050 - Price import reports success and discards the file's prices

> **TL;DR** — Importing a price file said "Imported N price(s)" and did nothing. Now the prices of the file wait in the table as changes, and "Apply to App Store" sends them after a confirmation.

## Symptom

Pricing → Import: a green "Import complete", and no price changed anywhere, for subscriptions and in-app purchases.

## Root cause

The endpoint only reads the file, and `handleImport` in `PricingPage.tsx` was empty in both tabs.

## Fix

- **Import.** `useManualPrices` finds Apple's nearest price for each row and puts the changes in the table, like typed prices. The 50% limit, the force switch and the confirmation apply. Rows that already match need no request. A file replaces whatever was waiting.
- **Message.** It says how many prices wait, how many moved to Apple's nearest price, and which territories were left out and why: no usable price, another currency, price tiers not loaded.
- **Reading.** `read_price_file` serves REST and MCP. An unreadable or empty price used to be read as 0, which would have become Apple's lowest price; it is left out and named. So are prices with two meanings: `1.200`, a percent cell, a territory listed twice. CSV files with semicolons and 4,99 are read. A broken file, one over 1 MB, or one with other columns than an export is a 400 with a reason.

Three faults next to it had to go first, because an import would have made them worse:

- The subscription tab kept typed prices and force switches when another subscription was selected, and offered them there.
- In the default mode "No changes (intro offer only)" the panel added a free trial, replacing all introductory offers, to any typed price. With prices waiting, the trial is now a switch that starts off.
- "Clear Preview" left typed prices in place.

The review closed more ways to a wrong price:

- A calculated preview that arrives after a clear, an import or a switch to another product is ignored. So is the answer for a typed price that is no longer pinned.
- The free trial switch goes back to off for another product and when no prices wait.
- The confirmation says how many territories have no current price, because the 50% limit cannot check them.

## Regression test

`backend/tests/test_price_file.py` and `frontend/src/lib/manualPrices.test.ts`. The page was checked in a browser with made-up data: import, limit, apply, another product, clear, trial only, broken file.
