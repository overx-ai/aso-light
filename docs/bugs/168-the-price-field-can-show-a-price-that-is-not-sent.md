---
id: 168
title: "The price field can show a price that is not the one sent"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 145 review
repo: aso-light
files: frontend/src/components/pricing/useManualPrices.ts, frontend/src/components/pricing/PriceGrid.tsx
release:
---

# BUG 168 - The price field can show a price that is not the one sent

> **TL;DR** — If a typed price cannot be looked up, or Apple's nearest price is the one that was already there, the field keeps your number while the earlier price is applied. Until fixed, compare the "Diff" column before you apply.

## Symptom

From reading the code, not reproduced.

- Type a price whose lookup fails. A message says "Price not set", but the field keeps the number, and the earlier typed price is still pending.
- Type a price that Apple rounds to the pending one. The field keeps the typed number.
- Type A, then B quickly. If the answer for A arrives last, A replaces B. The field then shows A.

## Root cause

The field is uncontrolled and gets a new value only when `suggested_price` changes. `onManualPriceChange` takes answers in the order they arrive.

## Fix

- After each answer, also a failed one, show the pending price in the field.
- Ignore an answer when a newer price was typed for the same territory.

## Regression test

Browser check with a faked API: a failed lookup and a rounded price put the pending price back; a late answer changes nothing.
